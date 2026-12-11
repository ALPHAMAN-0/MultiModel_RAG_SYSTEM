"""API behaviour: the required format, input checks and error handling."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.history import ChatHistory
from app.llm import LLMError
from app.main import create_app
from app.pipeline import RAGPipeline
from app.store import unknown_labels
from tests.conftest import TABLE, TEXT, FakeLLM, FakeStore


def make_client(tmp_path, llm=None, store=None) -> tuple[TestClient, FakeLLM, FakeStore]:
    llm = llm if llm is not None else FakeLLM()
    store = store or FakeStore()
    pipeline = RAGPipeline(store, llm, settings, ChatHistory(tmp_path / "h.db"))
    return TestClient(create_app(pipeline)), llm, store


def test_ask_returns_exact_format(tmp_path):
    client, llm, _ = make_client(tmp_path)
    r = client.post("/ask", json={"question": "Does ridge regression set weights to exactly zero?"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"answer", "sources"}
    assert body["sources"] == [
        {"section": "3.5 Regularisation", "page": 18, "type": "table", "label": "Table 3.5.1"}
    ]
    assert len(llm.calls) == 1


@pytest.mark.parametrize("payload", [{"question": ""}, {"question": "   \n\t "}])
def test_empty_question_is_rejected(tmp_path, payload):
    client, llm, _ = make_client(tmp_path)
    r = client.post("/ask", json=payload)
    assert r.status_code == 422
    assert "must not be empty" in r.json()["detail"]
    assert llm.calls == []


def test_missing_or_wrong_type_question(tmp_path):
    client, _, _ = make_client(tmp_path)
    assert client.post("/ask", json={}).status_code == 422
    assert client.post("/ask", json={"question": 42}).status_code == 422
    assert client.post("/ask", content=b"not json", headers={"content-type": "application/json"}).status_code == 422


def test_too_long_question(tmp_path):
    client, _, _ = make_client(tmp_path)
    r = client.post("/ask", json={"question": "why " * 600})
    assert r.status_code == 422
    assert "too long" in r.json()["detail"]


def test_llm_error_becomes_503(tmp_path):
    client, _, _ = make_client(tmp_path, llm=FakeLLM(LLMError("LLM API error 429: quota exceeded")))
    r = client.post("/ask", json={"question": "What is ridge regression?"})
    assert r.status_code == 503
    assert "quota exceeded" in r.json()["detail"]


def test_llm_bad_json_becomes_503(tmp_path):
    client, _, _ = make_client(tmp_path, llm=FakeLLM("Sure! Ridge is great."))
    r = client.post("/ask", json={"question": "What is ridge regression?"})
    assert r.status_code == 503
    assert "JSON" in r.json()["detail"]


def test_off_topic_question_skips_the_llm(tmp_path):
    client, llm, _ = make_client(tmp_path, store=FakeStore(similarity=0.30))
    r = client.post("/ask", json={"question": "What is the capital of France?"})
    assert r.status_code == 200
    assert r.json() == {"answer": "I don't know. The book does not cover this question.", "sources": []}
    assert llm.calls == []


def test_unanswerable_has_empty_sources_and_says_i_dont_know(tmp_path):
    reply = {"answerable": False, "answer": "The book does not give Adam's default learning rate.",
             "calculation": None, "sources": ["S1"]}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/ask", json={"question": "What is Adam's default learning rate?"}).json()
    assert body["sources"] == []
    assert body["answer"].startswith("I don't know")


def test_calculation_is_done_in_python(tmp_path):
    reply = {
        "answerable": True,
        "answer": "The predicted price is {{price}} thousand dollars (${{dollars}}).",
        "calculation": {"formula": "40 + 2.1*area - 1.5*age", "steps": [
            {"name": "price", "expression": "40 + 2.1*70 - 1.5*5", "unit": "thousand dollars"},
            {"name": "dollars", "expression": "price * 1000", "unit": "dollars"}]},
        "sources": ["S3"],
    }
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/chat", json={"question": "House: 70 m2, 5 years old. Price?"}).json()
    assert "179.5 thousand dollars ($179,500)" in body["answer"]
    assert "price = 40 + 2.1 × 70 − 1.5 × 5 = 179.5" in body["answer"]
    assert "Formula from the book: 40 + 2.1 × area − 1.5 × age" in body["answer"]
    assert "Result (computed in Python)" not in body["answer"]  # the placeholders already give it
    assert body["calculation"][0]["value"] == pytest.approx(179.5)
    assert body["sources"][0]["page"] == 16


def test_a_number_the_llm_computed_itself_is_replaced_by_the_python_result(tmp_path):
    # the real C6 reply from the evaluation: Python said e^1.2 = 3.32, the sentence said 1.5^3 = 3.375
    reply = {
        "answerable": True,
        "answer": "Three additional late payments multiply the odds of default by about 3.375. "
                  "I used the credit model from Section 3.2 (page 16).",
        "calculation": {"formula": "odds multiplier = exp(weight × Δx)", "steps": [
            {"name": "per_unit", "expression": "exp(0.4)", "unit": "factor"},
            {"name": "three_units", "expression": "per_unit**3", "unit": "factor"}]},
        "sources": ["S3"],
    }
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    answer = client.post("/ask", json={"question": "Weight 0.4; by what factor do 3 more late payments "
                                                   "multiply the odds?"}).json()["answer"]
    assert answer.startswith("Result (computed in Python): three_units = 3.32 factor.")
    assert "3.375" not in answer
    assert "I used the credit model from Section 3.2 (page 16)." in answer


def calc_reply(answer: str, sources: list[str]) -> dict:
    # weight -0.7 per extra year, two more years: exp(-0.7) = 0.4966 per year, 0.2466 for two
    return {"answerable": True, "answer": answer, "sources": sources,
            "calculation": {"formula": "odds multiplier = exp(weight × Δx)", "steps": [
                {"name": "per_year", "expression": "exp(-0.7)", "unit": "factor"},
                {"name": "two_years", "expression": "per_year * per_year", "unit": "factor"}]}}


def test_a_computed_value_written_out_by_the_llm_is_dropped(tmp_path):
    # a real reply: 0.50 is Python's one-year factor (0.4966) given as the answer for two years
    reply = calc_reply("Two more years multiply the odds by about 0.50. They multiply it by {{two_years}}.", ["S3"])
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    answer = client.post("/ask", json={"question": "Weight -0.7: factor for 2 more years?"}).json()["answer"]
    assert "0.50" not in answer
    assert answer.startswith("They multiply it by 0.2466.")


def test_the_final_result_written_out_is_kept(tmp_path):
    reply = {"answerable": True, "sources": ["S3"],
             "answer": "The sigmoid gives a probability of 0.881. I used sigmoid(z) = 1 / (1 + e^(-z)).",
             "calculation": {"formula": "sigmoid(z) = 1 / (1 + e^(-z))",
                             "steps": [{"name": "p", "expression": "1 / (1 + exp(-2))"}]}}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    answer = client.post("/ask", json={"question": "Sigmoid of z = 2?"}).json()["answer"]
    assert answer.startswith("The sigmoid gives a probability of 0.881.")  # 0.8808 rounded: kept, no prefix


def test_an_input_close_to_the_result_does_not_count_as_stating_it(tmp_path):
    # only the formula is left; its "1" is within rounding of 0.8808 but is not the result
    reply = {"answerable": True, "sources": ["S3"], "answer": "I used sigmoid(z) = 1 / (1 + e^(-z)).",
             "calculation": {"formula": "sigmoid(z) = 1 / (1 + e^(-z))",
                             "steps": [{"name": "p", "expression": "1 / (1 + exp(-2))"}]}}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    answer = client.post("/ask", json={"question": "Sigmoid of z = 2?"}).json()["answer"]
    assert answer.startswith("Result (computed in Python): p = 0.8808.")


def test_numbers_must_come_from_the_passages_the_answer_cites(tmp_path):
    store = FakeStore([TABLE, replace(TEXT, text="A weight of -0.7 halves the odds."),
                       replace(TEXT, id="c099", text="Dropout switches off 0.5 of the units.")])
    reply = calc_reply("The book's weight is -0.7. Each year multiplies the odds by 0.5.", ["S2"])
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply), store=store)
    answer = client.post("/ask", json={"question": "Factor for 2 more years?"}).json()["answer"]
    assert "The book's weight is -0.7." in answer  # -0.7 is in the cited passage
    assert "0.5 " not in answer and "by 0.5." not in answer  # 0.5 is only in a passage it did not cite
    assert answer.startswith("Result (computed in Python): two_years = 0.2466 factor.")


def test_bad_calculation_gives_no_number_instead_of_a_hole(tmp_path):
    reply = {"answerable": True, "answer": "It is {{x}} thousand dollars.",
             "calculation": {"formula": "x = a + b",
                             "steps": [{"name": "x", "expression": "__import__('os').system('ls')"}]},
             "sources": ["S1"]}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    r = client.post("/ask", json={"question": "compute something"})
    assert r.status_code == 200
    answer = r.json()["answer"]
    assert "could not be completed" in answer
    assert "no number is given" in answer
    assert "Formula from the book: x = a + b" in answer
    assert "{{" not in answer and "[value missing]" not in answer and "It is" not in answer


@pytest.mark.parametrize("cited", [[], ["S9"], None, "S2"])
def test_missing_citation_uses_the_figure_the_answer_names(tmp_path, cited):
    # FakeStore returns TABLE, FIGURE, TEXT: a blind "top hit" fallback would cite the table
    reply = {"answerable": True, "answer": "Reject (Figure 7.1.1, page 33).", "calculation": None,
             "sources": cited}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/ask", json={"question": "Loan tree: income 50k, debt 0.5?"}).json()
    assert body["sources"] == [
        {"section": "7.1 Decision Trees", "page": 33, "type": "figure", "label": "Figure 7.1.1"}
    ]


def test_missing_citation_uses_the_page_the_answer_names(tmp_path):
    reply = {"answerable": True, "answer": "The model is on page 16.", "calculation": None, "sources": ["S7"]}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/ask", json={"question": "Which house-price model?"}).json()
    assert [s["page"] for s in body["sources"]] == [16]


def test_not_ready_returns_503_and_health_degraded():
    app = create_app(None, load_on_startup=False)
    app.state.problem = "cannot read the book: PDF not found"
    with TestClient(app) as client:
        r = client.post("/ask", json={"question": "What is lasso?"})
        assert r.status_code == 503
        assert "PDF not found" in r.json()["detail"]
        health = client.get("/health").json()
        assert health["status"] == "degraded"


def test_chat_includes_evidence_for_tables_and_figures(tmp_path):
    reply = {"answerable": True, "answer": "Reject.", "calculation": None, "sources": ["S1", "S2"]}
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/chat", json={"question": "Loan tree?"}).json()
    kinds = {e["type"]: e for e in body["evidence"]}
    assert kinds["table"]["markdown"].startswith("|")
    assert kinds["figure"]["image_url"] == "/figures/figure-7-1-1.png"
    assert body["usage"]["input_tokens"] == 1000


def test_stream_sends_events_in_order(tmp_path):
    client, _, _ = make_client(tmp_path)
    with client.stream("POST", "/ask/stream", json={"question": "Ridge and zero weights?"}) as r:
        assert r.status_code == 200
        text = "".join(r.iter_text())
    events = [line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("event: ")]
    assert events[0] == "status" and "retrieved" in events and events[-1] == "done"
    done = json.loads(text.strip().split("data: ")[-1])
    assert done["sources"][0]["label"] == "Table 3.5.1"


def test_history_and_follow_up(tmp_path):
    client, llm, store = make_client(tmp_path)
    sid = "test-session"
    client.post("/ask", json={"question": "Does ridge set weights to zero?", "session_id": sid})
    client.post("/ask", json={"question": "And lasso?", "session_id": sid})
    # the short follow-up is searched together with the previous question;
    # the question alone is searched too, for the "I don't know" gate
    assert store.queries[-2:] == ["Does ridge set weights to zero? And lasso?", "And lasso?"]
    assert "Does ridge set weights to zero?" in llm.calls[-1][1]
    turns = client.get(f"/history/{sid}").json()["turns"]
    assert [t["question"] for t in turns] == ["Does ridge set weights to zero?", "And lasso?"]
    assert client.delete(f"/history/{sid}").json()["removed"] == 2
    assert client.post("/ask", json={"question": "x", "session_id": "bad id!"}).status_code == 422


def test_metrics_count_requests(tmp_path):
    client, _, _ = make_client(tmp_path)
    client.post("/ask", json={"question": "Ridge?"})
    m = client.get("/metrics").json()
    assert m["requests"] == 1 and m["llm_calls"] == 1 and m["input_tokens"] == 1000


@pytest.mark.parametrize("reply", [{"answerable": True, "answer": None, "sources": ["S1"]},
                                   {"answerable": True, "answer": "  ", "sources": ["S1"]}])
def test_empty_llm_answer_becomes_503(tmp_path, reply):
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    r = client.post("/ask", json={"question": "Does ridge set weights to zero?"})
    assert r.status_code == 503
    assert "empty answer" in r.json()["detail"]


@pytest.mark.parametrize("reply", [
    {"answerable": "false", "answer": "The book does not give Adam's default rate.", "sources": ["S1"]},
    {"answerable": True, "answer": "I don’t know. The book does not say.", "sources": ["S1"]},  # curly quote
    {"answer": "I don't know, the passages do not cover it.", "sources": ["S1"]},  # flag missing
])
def test_i_dont_know_never_has_sources(tmp_path, reply):
    client, _, _ = make_client(tmp_path, llm=FakeLLM(reply))
    body = client.post("/ask", json={"question": "What is Adam's default learning rate?"}).json()
    assert body["sources"] == []
    assert body["answer"].lower().startswith(("i don't know", "i don’t know"))
    assert body["answer"].lower().count("know") == 1  # not prefixed twice


def test_stream_turns_unexpected_errors_into_an_error_event(tmp_path):
    class BrokenStore(FakeStore):
        def search(self, query, k=6):
            raise RuntimeError("index file is corrupt")

    client, _, _ = make_client(tmp_path, store=BrokenStore())
    r = client.post("/ask/stream", json={"question": "Does ridge set weights to zero?"})
    assert r.status_code == 200
    events = [line.removeprefix("event: ") for line in r.text.splitlines() if line.startswith("event: ")]
    assert events[-1] == "error"
    assert "corrupt" not in r.text  # internals are logged, not sent


def test_unexpected_error_on_ask_is_json_500(tmp_path):
    class BrokenStore(FakeStore):
        def search(self, query, k=6):
            raise RuntimeError("boom")

    pipeline = RAGPipeline(BrokenStore(), FakeLLM(), settings, ChatHistory(tmp_path / "h.db"))
    client = TestClient(create_app(pipeline), raise_server_exceptions=False)
    r = client.post("/ask", json={"question": "Does ridge set weights to zero?"})
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal error. Please try again."}


def test_off_topic_follow_up_is_still_gated(tmp_path):
    """The gate looks at the question itself, not at the question glued to the previous one."""

    class TopicStore(FakeStore):
        def search(self, query, k=6):
            hits = super().search(query, k)
            sim = 0.8 if "ridge" in query.lower() else 0.3
            return [replace(h, similarity=sim) for h in hits]

    client, llm, _ = make_client(tmp_path, store=TopicStore())
    client.post("/ask", json={"question": "Does ridge set weights to zero?", "session_id": "s1"})
    r = client.post("/ask", json={"question": "And the capital of France?", "session_id": "s1"})
    assert r.json() == {"answer": "I don't know. The book does not cover this question.", "sources": []}
    assert len(llm.calls) == 1


def test_a_table_the_book_does_not_have_is_refused_without_the_llm(tmp_path):
    client, llm, _ = make_client(tmp_path)  # the passages found are about other tables
    r = client.post("/ask", json={"question": "What does Table 9.9.9 compare?"})
    assert r.json() == {"answer": "I don't know. The book has no Table 9.9.9.", "sources": []}
    assert llm.calls == []


def test_a_real_label_next_to_a_missing_one_still_goes_to_the_llm(tmp_path):
    client, llm, _ = make_client(tmp_path)
    r = client.post("/ask", json={"question": "Is Table 3.5.1 the same as Table 9.9.9?"})
    assert r.json()["sources"] != []
    assert len(llm.calls) == 1


def test_labels_named_in_a_question_are_matched_to_the_book():
    known = {"table 3.5.1", "figure 7.1.1", "table a.1.1"}
    text = "Compare table 3.5.1, Fig. 7.1.1, Table A.1.1, Eq. 9.9.9 and Figure 7.1.1 again"
    assert unknown_labels(text, known) == ["Equation 9.9.9"]
    assert unknown_labels("What is lasso?", known) == []
