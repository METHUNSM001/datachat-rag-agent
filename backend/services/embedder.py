"""Gemini embedding client with batching and exponential retry."""
from __future__ import annotations
import logging
import time
from typing import Sequence
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


class GeminiEmbedder:
    """Generate retrieval embeddings using the configured Gemini model."""
    def __init__(self, api_key: str, model: str, batch_size: int = 32, retries: int = 4):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured")
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.batch_size = batch_size
        self.retries = retries

    def embed(self, texts: Sequence[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        """Embed text in batches, retrying transient API failures with backoff."""
        output: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start:start + self.batch_size])
            if not batch:
                continue
            for attempt in range(self.retries):
                try:
                    response = self.client.models.embed_content(
                        model=self.model,
                        contents=batch,
                        config=types.EmbedContentConfig(task_type=task_type),
                    )
                    output.extend([list(item.values) for item in response.embeddings])
                    break
                except Exception as exc:  # SDK exceptions vary by API version
                    logger.warning("Embedding request failed (attempt %s/%s): %s", attempt + 1, self.retries, exc)
                    if attempt + 1 == self.retries:
                        raise
                    time.sleep(min(2 ** attempt, 12))
        return output
