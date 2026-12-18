"""Environment-backed application configuration."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    """Central application settings."""
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    EMB_MODEL = os.getenv("EMB_MODEL", "gemini-embedding-001")
    SIM_THRESHOLD = _float_env("SIM_THRESHOLD", 0.35)
    MAX_FILE_MB = _int_env("MAX_FILE_MB", 20)
    MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
    UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
    CHROMA_DIR = Path(os.getenv("CHROMA_DIR", str(BASE_DIR / "chroma_db")))
    CHUNK_SIZE = 800
    CHUNK_OVERLAP = 100
    EMBED_BATCH_SIZE = 32
    MAX_AGENT_ITERATIONS = 5
