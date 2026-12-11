"""Extraction and chunking checks on the real book (skipped if the PDF is not in data/).

These are the promises from the task: every table, figure and formula is found
and linked to its number, caption, section and page; nothing is cut in half.
"""

from __future__ import annotations

import pytest

from app.chunker import chunk_document
from app.parser import PDFReadError, open_pdf, parse_pdf, printed_page_label
from app.tables import _build
from app.text import join_wrapped
from tests.conftest import PDF, needs_pdf


@pytest.fixture(scope="module")
def doc():
    return parse_pdf(PDF)


@pytest.fixture(scope="module")
def chunks(doc):
    return chunk_document(doc)


@needs_pdf
def test_finds_every_table_figure_and_equation(doc):
    assert len(doc.tables) == 15
    assert len(doc.figures) == 18
    assert [e for b in doc.blocks for e in b.equations] == [
        "Equation 2.2.1", "Equation 2.3.1", "Equation 3.1.1", "Equation 4.1.1"
    ]
    for item in doc.tables + doc.figures:
        assert item.caption and item.section and 1 <= item.page <= 48


@needs_pdf
@pytest.mark.parametrize(
    "label, section, page",
    [
        ("Table 3.5.1", "3.5 Regularisation", 18),
        ("Table A.1.1", "A.1 Algorithm Selection Guide", 47),
        ("Figure 7.1.1", "7.1 Decision Trees", 33),
        ("Figure 3.4.1", "3.4 The Bias–Variance Trade-off", 18),  # a float printed after the 3.5 heading
    ],
)
def test_labels_link_to_section_and_page(chunks, label, section, page):
    c = next(c for c in chunks if c.label == label)
    assert (c.section, c.page) == (section, page)


@needs_pdf
@pytest.mark.parametrize(
    "label, pdf_page, printed",
    [("Table 1.3.1", 7, 3), ("Figure 7.1.1", 33, 29), ("Table A.1.1", 47, 43)],
)
def test_chunks_cite_the_page_printed_in_the_book(chunks, label, pdf_page, printed):
    # the cover, preface and contents come first: PDF page 33 is printed page 29
    c = next(c for c in chunks if c.label == label)
    assert (c.page, c.printed_page) == (pdf_page, printed)
    assert c.text.splitlines()[0].endswith(f"| page {printed}]")  # the header the LLM reads


@needs_pdf
def test_the_preface_is_cited_with_its_roman_page_number(chunks):
    preface = next(c for c in chunks if c.section == "Preface")
    assert (preface.page, preface.printed_page) == (2, "ii")


def test_printed_page_falls_back_to_the_pdf_page():
    assert printed_page_label(["i", "ii", "1"], 3) == "1"
    assert printed_page_label(["i", "ii", " "], 3) == "3"  # a page without a label
    assert printed_page_label([], 7) == "7"  # a PDF without page labels


@needs_pdf
def test_table_rows_and_columns_stay_together(doc, chunks):
    a11 = next(t for t in doc.tables if t.label == "Table A.1.1")
    assert a11.header == ["Algorithm", "Interpretability", "Needs scaling", "Scales to big data", "Best suited for"]
    slow = [r[0] for r in a11.rows if r[3] == "slow"]
    assert slow == ["k-nearest neighbours", "Kernel SVM"]

    t351 = next(t for t in doc.tables if t.label == "Table 3.5.1")
    row = next(r for r in t351.rows if r[0] == "Sets weights exactly to zero")
    assert row[1:] == ["no", "no", "yes"]  # OLS, ridge, lasso

    for t in doc.tables:  # each table is one chunk holding every row
        holders = [c for c in chunks if c.label == t.label]
        assert len(holders) == 1
        assert all(r[0] in holders[0].text for r in t.rows if r[0])


@needs_pdf
def test_formulas_and_worked_examples_are_never_split(doc, chunks):
    blocks = [b for b in doc.blocks if b.kind == "worked_example" or b.equations]
    assert len([b for b in blocks if b.kind == "worked_example"]) == 10
    for b in blocks:
        assert sum(b.text in c.text for c in chunks) == 1, b.label
    bayes = next(c for c in chunks if c.label == "Equation 2.2.1")
    assert "P(hypothesis | evidence) = (P(evidence | hypothesis) × P(hypothesis)) / (P(evidence))" in bayes.text
    sigmoid = next(c for c in chunks if c.label == "Equation 4.1.1")
    assert "sigmoid(z) = 1 / (1 + e^(−z))" in sigmoid.text


@needs_pdf
def test_house_price_example_is_one_chunk_on_page_16(chunks):
    c = next(c for c in chunks if "Reading a fitted model" in c.text)
    assert c.page == 16 and "intercept of 40" in c.text and "−1.5 on age" in c.text


@needs_pdf
def test_chunks_are_sized_and_located(chunks):
    for c in chunks:
        assert 1 <= c.page <= 48 and c.section and c.type in {"text", "table", "figure", "formula"}
        if c.type in ("text", "formula"):
            assert len(c.text) < 2000
    assert len({c.id for c in chunks}) == len(chunks)


@needs_pdf
def test_figure_inner_text_is_kept(doc):
    fig = next(f for f in doc.figures if f.label == "Figure 3.2.1")
    assert "1.91" in fig.inner_text and "3.43" in fig.inner_text  # this fact is only in the figure


def test_unreadable_files_raise_clear_errors(tmp_path):
    with pytest.raises(PDFReadError, match="not found"):
        open_pdf(tmp_path / "missing.pdf")
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf at all")
    with pytest.raises(PDFReadError):
        open_pdf(broken)


def test_wrapped_table_rows_are_merged():
    raw = [
        ["Algorithm", "Interpret-", "Scales", "to", "Best"],
        ["", "ability", "big data", "", ""],
        ["Linear / logistic re-", "high", "yes", "", "baselines,"],
        ["gression", "", "", "", "many features"],
        ["Kernel SVM", "low", "slow", "", "medium-sized"],
    ]
    header, rows = _build(raw, row_ys=[10, 20, 40, 50, 60], rule_y=30)
    assert header == ["Algorithm", "Interpretability", "Scales to big data", "Best"]
    assert rows == [
        ["Linear / logistic regression", "high", "yes", "baselines, many features"],
        ["Kernel SVM", "low", "slow", "medium-sized"],
    ]


def test_join_wrapped_keeps_en_dash_and_drops_soft_hyphen():
    assert join_wrapped("expectation–", "maximisation") == "expectation–maximisation"
    assert join_wrapped("reinforce-", "ment") == "reinforcement"
    assert join_wrapped("plain", "words") == "plain words"
