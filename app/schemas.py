"""Request and response models for the API."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.config import settings


class AskRequest(BaseModel):
    question: str = Field(
        ..., description="A question about the book", examples=["Does ridge regression set weights to exactly zero?"]
    )
    session_id: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description="Optional: keeps chat history so follow-up questions work",
    )

    @field_validator("question")
    @classmethod
    def check_question(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("question must not be empty")
        if len(v) > settings.max_question_chars:
            raise ValueError(f"question is too long (max {settings.max_question_chars} characters)")
        return v


# The page number printed in the book (PDF page 33 is printed page 29). A number for every
# chapter and appendix page; the roman numeral for the front matter ("ii" in the preface).
PrintedPage = Annotated[int, Field(ge=1)] | str


class Source(BaseModel):
    section: str
    page: PrintedPage
    type: Literal["text", "table", "figure", "formula"]
    label: str = ""


class AskResponse(BaseModel):
    """Exactly the format NidusLab asked for."""

    answer: str
    sources: list[Source]


class Step(BaseModel):
    name: str
    expression: str
    value: float
    unit: str = ""


class Evidence(BaseModel):
    """A table or figure to show next to the answer on the web page."""

    label: str
    type: str
    page: PrintedPage
    caption: str = ""
    image_url: str | None = None
    markdown: str | None = None


class ChatResponse(AskResponse):
    """/ask plus extras for the web page: evidence, working, timing and cost."""

    answerable: bool
    session_id: str | None = None
    calculation: list[Step] = []
    evidence: list[Evidence] = []
    timings_ms: dict[str, float] = {}
    usage: dict[str, float | int | str] = {}
    images_read: list[str] = Field(default=[], description="figures whose picture the vision LLM was shown")


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    problem: str | None = None
    chunks: int = 0
    llm: str = ""
    vision: str = Field(default="", description="the model that reads figure pictures, if any")
    index: dict = {}
