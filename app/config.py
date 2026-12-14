import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    base_url: str = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    model: str = os.getenv("LLM_MODEL", "llama3.2:3b")
    api_key: str = os.getenv("LLM_API_KEY", "ollama")
    max_retries: int = int(os.getenv("LLM_MAX_RETRIES", "1"))
    confidence_threshold: float = float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))

settings = Settings()
