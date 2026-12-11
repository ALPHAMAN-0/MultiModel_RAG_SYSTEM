"""Multimodal parts: image search over the figure pictures, and figure pictures sent to a
vision LLM (with a fallback to text only). No model downloads: embedders and HTTP are faked."""

from __future__ import annotations

import base64
import io
import json
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import indexing, llm
from app.chunker import Chunk
from app.config import settings
from app.images import image_bytes
from app.llm import GeminiClient, GroqClient, ImageInput, LLMError, NIMClient, make_llm
from app.main import create_app
from app.pipeline import RAGPipeline
from app.store import VectorStore
from tests.conftest import FIGURE, TABLE, TEXT, FakeLLM, FakeStore, chunk, needs_pdf
from tests.test_llm import chat_reply, nim_settings

PNG = base64.b64decode(  # a 1x1 PNG
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)

# ---------------------------------------------------------------- image search


class FakeTextEmbedder:
    """Text vectors: 'tree' points to the text chunk, not to the figure."""

    model_name = "fake-text"

    def embed_documents(self, texts):
        return np.array([[1, 0, 0], [0.9, 0.1, 0], [0.8, 0, 0.6]][: len(texts)], dtype="float32")

    def embed_query(self, text):
        return np.array([[1, 0, 0]], dtype="float32")


class FakeImageEmbedder:
    """The question matches the picture strongly."""

    def __init__(self, model_name="fake-clip"):
        self.model_name = model_name

    def embed_images(self, paths):
        return np.array([[1.0, 0.0]] * len(paths), dtype="float32")

    def embed_query(self, text):
        return np.array([[1.0, 0.0]], dtype="float32")


def small_book(tmp_path) -> tuple[list[Chunk], object]:
    figures = tmp_path / "figures"
    figures.mkdir()
    (figures / "figure-7-1-1.png").write_bytes(PNG)
    chunks = [
        chunk("c1", "zzz one", page=10),
        chunk("c2", "zzz two", page=11),
        chunk("c3", "zzz drawing", page=33, type="figure", label="Figure 7.1.1", image="figure-7-1-1.png"),
    ]
    return chunks, figures


def test_a_matching_picture_lifts_its_figure(tmp_path):
    chunks, figures = small_book(tmp_path)
    store = VectorStore.build(chunks, FakeTextEmbedder(), None, FakeImageEmbedder(), figures)
    assert store.meta["image_model"] == "fake-clip" and store.meta["image_chunks"] == ["c3"]

    store.image_weight = 0.0  # text only: the figure is third
    assert [h.chunk.id for h in store.search("what does the tree decide?", k=3)] == ["c1", "c2", "c3"]

    store.image_weight = 0.2  # with the picture: the figure comes first
    hits = store.search("what does the tree decide?", k=3)
    assert hits[0].chunk.id == "c3"
    assert hits[0].image_similarity == pytest.approx(1.0)
    assert hits[1].image_similarity is None  # text chunks have no picture


def test_image_index_is_saved_and_loaded(tmp_path):
    chunks, figures = small_book(tmp_path)
    VectorStore.build(chunks, FakeTextEmbedder(), None, FakeImageEmbedder(), figures).save(tmp_path / "index")
    assert (tmp_path / "index" / "image.index").exists()

    loaded = VectorStore.load(tmp_path / "index", FakeTextEmbedder(), FakeImageEmbedder())
    assert loaded.image_embedder is not None and loaded.image_rows == [2]

    text_only = VectorStore.load(tmp_path / "index", FakeTextEmbedder())  # IMAGE_EMBED_MODEL=none
    assert text_only.image_embedder is None
    with pytest.raises(ValueError, match="rebuild"):  # another image model: the index must be rebuilt
        VectorStore.load(tmp_path / "index", FakeTextEmbedder(), FakeImageEmbedder("other-clip"))


def test_old_index_without_images_asks_for_a_rebuild(tmp_path):
    chunks, _ = small_book(tmp_path)
    VectorStore.build(chunks, FakeTextEmbedder()).save(tmp_path / "index")
    with pytest.raises(ValueError, match="rebuild"):
        VectorStore.load(tmp_path / "index", FakeTextEmbedder(), FakeImageEmbedder())


def test_an_index_from_an_older_version_asks_for_a_rebuild(tmp_path):
    chunks, _ = small_book(tmp_path)
    VectorStore.build(chunks, FakeTextEmbedder()).save(tmp_path / "index")
    meta_file = tmp_path / "index" / "meta.json"
    meta = json.loads(meta_file.read_text())
    del meta["format"]  # saved before chunks knew their printed page: it would cite PDF pages
    meta_file.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="rebuild"):
        VectorStore.load(tmp_path / "index", FakeTextEmbedder())


def test_large_pictures_are_shrunk_for_the_vision_model(tmp_path):
    from PIL import Image

    noise = np.random.default_rng(0).integers(0, 255, (500, 500, 3), dtype=np.uint8)  # does not compress
    path = tmp_path / "big.png"
    Image.fromarray(noise).save(path)
    assert path.stat().st_size > 400_000
    data = image_bytes(path, max_bytes=400_000)
    assert len(data) <= 400_000
    shrunk = Image.open(io.BytesIO(data))
    assert shrunk.format == "PNG" and shrunk.width < 500

    (tmp_path / "small.png").write_bytes(PNG)
    assert image_bytes(tmp_path / "small.png") == PNG  # small pictures are sent unchanged


# ---------------------------------------------------------------- pictures sent to the LLM

FIGURE_REPLY = {
    "answerable": True,
    "answer": "Reject: income above 40k, then debt ratio above 0.45 (Figure 7.1.1, page 33).",
    "calculation": None,
    "sources": ["S2"],
}


def vision_pipeline(tmp_path, llm_client, chunks=(TABLE, FIGURE, TEXT), **changes):
    figures = tmp_path / "figures"
    figures.mkdir(exist_ok=True)
    (figures / "figure-7-1-1.png").write_bytes(PNG)
    s = replace(settings, figures_dir=figures, **changes)
    return RAGPipeline(FakeStore(chunks), llm_client, s)


def test_a_top_figure_is_sent_as_a_picture(tmp_path):
    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    result = vision_pipeline(tmp_path, fake).ask("Loan tree: income above 40k, debt ratio 0.5. Approve?")
    sent = fake.images[0]
    assert [img.label for img in sent] == ["Figure 7.1.1"] and sent[0].data == PNG
    assert "image 1 is Figure 7.1.1 (passage S2)" in fake.calls[0][1]
    assert result.images == ["Figure 7.1.1"]
    assert result.usage["model"] == "fake-vision"
    assert result.sources == [{"section": "7.1 Decision Trees", "page": 33, "type": "figure", "label": "Figure 7.1.1"}]


@pytest.mark.parametrize(
    "fake, changes",
    [
        (FakeLLM(FIGURE_REPLY, supports_images=False), {}),  # a text-only model
        (FakeLLM(FIGURE_REPLY, supports_images=True), {"vision": False}),  # VISION=off
        (FakeLLM(FIGURE_REPLY, supports_images=True), {"max_images": 0}),
    ],
)
def test_no_picture_when_vision_is_not_available(tmp_path, fake, changes):
    result = vision_pipeline(tmp_path, fake, **changes).ask("Loan tree: income above 40k. Approve?")
    assert fake.images == [[]] and result.images == []
    assert "Pictures attached" not in fake.calls[0][1]


def test_a_figure_far_down_the_list_is_not_sent(tmp_path):
    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    chunks = (TABLE, TEXT, replace(TEXT, id="c011"), FIGURE)  # the figure is passage S4
    vision_pipeline(tmp_path, fake, chunks).ask("Loan tree: income above 40k. Approve?")
    assert fake.images == [[]]


def test_a_figure_that_matches_much_worse_is_not_sent(tmp_path):
    class UnevenStore(FakeStore):
        def search(self, query, k=6):
            hits = super().search(query, k)
            for h in hits:
                h.similarity = 0.60 if h.chunk.type == "figure" else 0.80  # figure 0.20 below the best
            return hits

    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    pipeline = vision_pipeline(tmp_path, fake)
    pipeline.store = UnevenStore()
    pipeline.ask("Loan tree: income above 40k. Approve?")
    assert fake.images == [[]]


def test_a_named_figure_is_always_sent(tmp_path):
    class NamedStore(FakeStore):
        def search(self, query, k=6):
            hits = super().search(query, k)
            for h in hits:
                h.similarity = 0.55 if h.chunk.type == "figure" else 0.80
                h.forced = h.chunk.type == "figure"
            return hits

    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    pipeline = vision_pipeline(tmp_path, fake)
    pipeline.store = NamedStore()
    pipeline.ask("What does Figure 7.1.1 show?")
    assert [img.label for img in fake.images[0]] == ["Figure 7.1.1"]


def test_a_missing_picture_only_costs_the_picture(tmp_path):
    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    pipeline = vision_pipeline(tmp_path, fake)
    (pipeline.settings.figures_dir / "figure-7-1-1.png").unlink()
    result = pipeline.ask("Loan tree: income above 40k. Approve?")
    assert fake.images == [[]] and result.answer.startswith("Reject")


@pytest.mark.parametrize(
    "vision_reply",
    [
        LLMError("LLM API error 503: content safety screening is temporarily unavailable"),
        "not json at all",
        {"answerable": True, "answer": "  ", "calculation": None, "sources": []},
    ],
)
def test_a_failing_vision_call_falls_back_to_text(tmp_path, vision_reply):
    fake = FakeLLM(FIGURE_REPLY, supports_images=True, vision_reply=vision_reply)
    result = vision_pipeline(tmp_path, fake).ask("Loan tree: income above 40k. Approve?")
    assert [len(i) for i in fake.images] == [1, 0]  # first with the picture, then text only
    assert result.answer.startswith("Reject") and result.images == []


def test_api_shows_which_pictures_were_read(tmp_path):
    fake = FakeLLM(FIGURE_REPLY, supports_images=True)
    client = TestClient(create_app(vision_pipeline(tmp_path, fake)))
    question = {"question": "Loan tree: income above 40k, debt ratio 0.5. Approve?"}

    ask = client.post("/ask", json=question).json()
    assert set(ask) == {"answer", "sources"}  # the required format does not change
    assert client.post("/chat", json=question).json()["images_read"] == ["Figure 7.1.1"]
    assert client.get("/health").json()["vision"] == "fake/vision"


# ---------------------------------------------------------------- the request each provider gets

IMAGE = ImageInput("Figure 7.1.1", PNG)


def test_nim_sends_pictures_to_the_vision_model(fake_post):
    calls, replies = fake_post
    replies.append(chat_reply(json.dumps(FIGURE_REPLY)))
    client = NIMClient("test-key", "nvidia/text-model", vision_model="nvidia/vl-model")
    resp = client.complete_json("system", "question", [IMAGE])
    body = calls[0]["json"]
    assert body["model"] == "nvidia/vl-model" and resp.model == "nvidia/vl-model"
    text, picture = body["messages"][1]["content"]
    assert text == {"type": "text", "text": "question"}
    assert picture["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(PNG).decode()


def test_nim_without_pictures_uses_the_text_model(fake_post):
    calls, replies = fake_post
    replies.append(chat_reply(json.dumps(FIGURE_REPLY)))
    NIMClient("test-key", "nvidia/text-model", vision_model="nvidia/vl-model").complete_json("system", "question")
    assert calls[0]["json"]["model"] == "nvidia/text-model"
    assert calls[0]["json"]["messages"][1]["content"] == "question"


def test_a_failing_picture_request_is_retried_only_once(fake_post):
    calls, replies = fake_post
    busy = {"error": {"message": "content safety screening is temporarily unavailable"}}
    replies.extend([llm.httpx.Response(503, json=busy) for _ in range(4)])
    client = NIMClient("test-key", "nvidia/text-model", retries=3, vision_model="nvidia/vl-model")
    with pytest.raises(LLMError, match="503"):
        client.complete_json("system", "question", [IMAGE])
    assert len(calls) == 2  # fall back to text quickly instead of 4 tries


def test_gemini_reads_pictures_with_the_same_model(fake_post):
    calls, replies = fake_post
    replies.append(llm.httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": json.dumps(FIGURE_REPLY)}]}}],
        "usageMetadata": {"promptTokenCount": 1500, "candidatesTokenCount": 60},
    }))
    client = GeminiClient("test-key", "gemini-2.5-flash")
    assert client.supports_images
    client.complete_json("system", "question", [IMAGE])
    parts = calls[0]["json"]["contents"][0]["parts"]
    assert parts[0] == {"text": "question"}
    assert parts[1] == {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(PNG).decode()}}


def test_which_clients_can_read_pictures():
    assert not GroqClient("k", "llama-3.3-70b-versatile").supports_images  # no GROQ_VISION_MODEL set
    assert GroqClient("k", "llama-3.3-70b-versatile", vision_model="some-vision-model").supports_images
    client = make_llm(nim_settings(nim_vision_model="nvidia/vl-model"))
    assert client.supports_images and client.vision_name == "nim/nvidia/vl-model"
    assert not make_llm(nim_settings(nim_vision_model="")).supports_images


def test_a_failing_gemini_picture_request_is_retried_only_once(fake_post):
    calls, replies = fake_post
    replies.extend([llm.httpx.Response(503, json={"error": {"message": "overloaded"}}) for _ in range(4)])
    with pytest.raises(LLMError, match="503"):
        GeminiClient("test-key", "gemini-2.5-flash", retries=3).complete_json("system", "question", [IMAGE])
    assert len(calls) == 2


# ---------------------------------------------------------------- startup without pictures


def test_an_image_model_that_cannot_load_only_turns_picture_search_off(monkeypatch):
    def no_download(*args, **kwargs):
        raise OSError("no internet")

    monkeypatch.setattr(indexing, "ImageEmbedder", no_download)
    assert indexing.make_image_embedder(replace(settings, image_embed_model="jinaai/jina-clip-v1")) is None


def test_missing_pictures_are_rendered_when_a_saved_index_is_loaded(tmp_path, monkeypatch):
    """A new Docker container keeps the index volume but starts without the PNGs."""
    chunks, figures = small_book(tmp_path)
    VectorStore.build(chunks, FakeTextEmbedder(), None, FakeImageEmbedder(), figures).save(tmp_path / "index")
    empty = tmp_path / "new-container-figures"
    rendered = []
    monkeypatch.setattr(indexing, "Embedder", lambda *a: FakeTextEmbedder())
    monkeypatch.setattr(indexing, "make_image_embedder", lambda s: FakeImageEmbedder())
    monkeypatch.setattr(indexing, "render_missing_figures", lambda s: rendered.append(s.figures_dir))

    store = indexing.load_or_build(replace(settings, index_dir=tmp_path / "index", figures_dir=empty))
    assert store.image_embedder is not None and rendered == [empty]

    rendered.clear()  # the pictures are there: nothing to do
    indexing.load_or_build(replace(settings, index_dir=tmp_path / "index", figures_dir=figures))
    assert rendered == []

    def no_pdf(s):
        raise FileNotFoundError("the PDF is gone")

    monkeypatch.setattr(indexing, "render_missing_figures", no_pdf)  # the index still loads
    assert indexing.load_or_build(replace(settings, index_dir=tmp_path / "index", figures_dir=empty)) is not None


@needs_pdf
def test_render_missing_figures_draws_every_figure_once(tmp_path):
    s = replace(settings, figures_dir=tmp_path)
    assert indexing.render_missing_figures(s) == 18
    assert len(list(tmp_path.glob("figure-*.png"))) == 18
    assert indexing.render_missing_figures(s) == 0
