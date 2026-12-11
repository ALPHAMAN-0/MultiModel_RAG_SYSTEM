"""Settings, read once from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
NIM_HOSTED_URL = "https://integrate.api.nvidia.com/v1"
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _on(name: str, default: str = "1") -> bool:
    return _env(name, default).lower() not in ("0", "false", "no", "off", "")


def _path(name: str, default: str) -> Path:
    value = Path(_env(name, default))
    return value if value.is_absolute() else ROOT / value


@dataclass(frozen=True)
class Settings:
    # files
    pdf_path: Path = field(default_factory=lambda: _path("PDF_PATH", "data/Machine_Learning_Essentials.pdf"))
    index_dir: Path = field(default_factory=lambda: _path("INDEX_DIR", "index"))
    figures_dir: Path = field(default_factory=lambda: _path("FIGURES_DIR", "data/figures"))
    figure_descriptions: Path = field(
        default_factory=lambda: _path("FIGURE_DESCRIPTIONS", "data/figure_descriptions.json")
    )
    history_db: Path = field(default_factory=lambda: _path("HISTORY_DB", "history.db"))
    embed_cache: Path = field(default_factory=lambda: _path("EMBED_CACHE", "models"))

    # LLM
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "gemini").lower())
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-2.5-flash"))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))
    groq_vision_model: str = field(default_factory=lambda: _env("GROQ_VISION_MODEL"))  # empty: text only
    # NVIDIA NIM: the hosted API catalog (build.nvidia.com), or a self-hosted NIM via NIM_BASE_URL
    nvidia_api_key: str = field(default_factory=lambda: _env("NVIDIA_API_KEY"))
    nim_model: str = field(default_factory=lambda: _env("NIM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b"))
    nim_base_url: str = field(default_factory=lambda: _env("NIM_BASE_URL", NIM_HOSTED_URL))
    # used instead of NIM_MODEL when figure images are sent with the question
    nim_vision_model: str = field(
        default_factory=lambda: _env("NIM_VISION_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    )
    llm_timeout_s: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT_S", "60")))
    llm_max_retries: int = field(default_factory=lambda: int(_env("LLM_MAX_RETRIES", "3")))
    # price per 1M tokens, used only for the cost estimate (free tiers cost $0)
    price_in_per_m: float = field(default_factory=lambda: float(_env("PRICE_INPUT_PER_M", "0.30")))
    price_out_per_m: float = field(default_factory=lambda: float(_env("PRICE_OUTPUT_PER_M", "2.50")))

    # retrieval
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "BAAI/bge-small-en-v1.5"))
    top_k: int = field(default_factory=lambda: int(_env("TOP_K", "6")))
    # below this cosine similarity (and with no keyword match) we answer "I don't know"
    # without calling the LLM. Tuned on eval/questions.json, see TEST_REPORT.md.
    min_similarity: float = field(default_factory=lambda: float(_env("MIN_SIMILARITY", "0.50")))

    # multimodal: search the figure pictures, and show them to a vision LLM when answering
    image_embed_model: str = field(
        default_factory=lambda: "" if _env("IMAGE_EMBED_MODEL").lower() == "none"
        else _env("IMAGE_EMBED_MODEL", "jinaai/jina-clip-v1")
    )
    image_weight: float = field(default_factory=lambda: float(_env("IMAGE_WEIGHT", "0.2")))
    image_pool: int = field(default_factory=lambda: int(_env("IMAGE_POOL", "3")))
    vision: bool = field(default_factory=lambda: _on("VISION"))
    max_images: int = field(default_factory=lambda: int(_env("MAX_IMAGES", "2")))

    # API
    max_question_chars: int = field(default_factory=lambda: int(_env("MAX_QUESTION_CHARS", "1000")))


settings = Settings()
