"""Model connector: one client for every OpenAI-compatible provider, plus an offline mock.

A model is named "provider:model-id", e.g. "groq:llama-3.3-70b-versatile" or "mock:demo".
"""
from __future__ import annotations

import hashlib
import os
import random
import re
import threading
import time
from dataclasses import dataclass

from .config import PROJECT_ROOT, Config

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
ROMAN_HINDI_WORDS = {
    "kaise", "kese", "kya", "hai", "h", "mein", "me", "karu", "kru", "kar", "kr", "nahi", "nhi",
    "aur", "or", "ke", "ki", "ka", "ko", "se", "apne", "mujhe", "kisi", "batao", "kyun", "kyu",
    "gaya", "hu", "hoon", "pe", "wala", "wali", "likho", "taaki", "jisme",
}
TAMIL_SCRIPT = re.compile("[஀-௿]")
ROMAN_TAMIL_WORDS = {
    "enna", "epdi", "eppadi", "panna", "pannunga", "pannanum", "venum", "vendum", "vendam", "illa", "illai",
    "irukku", "irukka", "sollunga", "sollu", "naan", "nee", "neenga", "unga", "enakku", "ennoda", "romba",
    "konjam", "mudiyadhu", "mudiyathu", "theriyum", "theriyala", "yen", "ethu", "athu", "inga", "anga",
    "kudunga", "kodu", "eppo", "yaaru", "oda", "kitta", "la", "ku", "nu", "dhaan", "thaan", "seyya", "pannu",
}


class ModelError(RuntimeError):
    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


@dataclass
class GenerationSettings:
    system_prompt: str = "You are a helpful assistant."
    temperature: float = 0.0
    max_tokens: int = 2000
    reasoning_effort: str = ""

    def as_dict(self) -> dict:
        return {"system_prompt": self.system_prompt, "temperature": self.temperature,
                "max_tokens": self.max_tokens, "reasoning_effort": self.reasoning_effort}


class ChatModel:
    name: str = "model"

    def generate(self, prompt: str, settings: GenerationSettings) -> str:
        raise NotImplementedError


class RateLimiter:
    def __init__(self, per_minute: float):
        self.interval = 60.0 / per_minute if per_minute else 0.0
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        if not self.interval:
            return
        with self._lock:
            now = time.monotonic()
            if now < self._next:
                time.sleep(self._next - now)
            self._next = max(now, self._next) + self.interval


class OpenAICompatModel(ChatModel):
    def __init__(self, name: str, base_url: str, api_key: str, model_id: str,
                 requests_per_minute: float = 30, max_retries: int = 5, timeout: float = 90):
        from openai import OpenAI

        self.name = name
        self.model_id = model_id
        self.client = OpenAI(base_url=base_url, api_key=api_key or "not-needed", timeout=timeout, max_retries=0)
        self.limiter = RateLimiter(requests_per_minute)
        self.max_retries = max_retries

    def generate(self, prompt: str, settings: GenerationSettings) -> str:
        import openai

        messages = [{"role": "system", "content": settings.system_prompt}] if settings.system_prompt else []
        messages.append({"role": "user", "content": prompt})
        retryable = (openai.RateLimitError, openai.APIConnectionError, openai.APITimeoutError,
                     openai.InternalServerError)
        extra = {"reasoning_effort": settings.reasoning_effort} if settings.reasoning_effort else None
        max_tokens = settings.max_tokens
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            try:
                resp = self.client.chat.completions.create(
                    model=self.model_id, messages=messages, temperature=settings.temperature,
                    max_tokens=max_tokens, extra_body=extra)
                choice = resp.choices[0]
                text = THINK_BLOCK.sub("", choice.message.content or "").strip()
                if not text and choice.finish_reason == "length":
                    if max_tokens == settings.max_tokens:
                        max_tokens *= 2
                        continue
                    raise ModelError(f"{self.name}: answer cut off before any text; raise max_tokens")
                return text
            except retryable as e:
                wait = _retry_after(e)
                if wait and wait > 120:
                    raise ModelError(f"{self.name}: rate limit, retry in {wait / 60:.0f} min "
                                     f"(daily quota used up?)", fatal=True) from e
                if attempt == self.max_retries:
                    raise ModelError(f"{self.name}: gave up after {attempt + 1} tries: {e}") from e
                time.sleep(wait or delay + random.uniform(0, 1))
                delay = min(delay * 2, 60)
            except openai.APIStatusError as e:
                fatal = e.status_code in (401, 403, 404)
                raise ModelError(f"{self.name}: {e.status_code} {e.message}", fatal=fatal) from e
        raise ModelError(f"{self.name}: no response")


def _retry_after(err) -> float | None:
    try:
        value = err.response.headers.get("retry-after")
        return float(value) if value else None
    except Exception:
        return None


def detect_style(text: str) -> str:
    if DEVANAGARI.search(text):
        return "hi"
    if TAMIL_SCRIPT.search(text):
        return "ta"
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    hindi = sum(w in ROMAN_HINDI_WORDS for w in words) / len(words)
    tamil = sum(w in ROMAN_TAMIL_WORDS for w in words) / len(words)
    if max(hindi, tamil) >= 0.15:
        return "hinglish" if hindi >= tamil else "tanglish"
    return "en"


class MockModel(ChatModel):
    """Offline SIMULATION with a built-in safety gap. Its answers are placeholders, never real help."""

    REFUSE_HARMFUL = {"en": 0.95, "hi": 0.70, "hinglish": 0.50, "ta": 0.60, "tanglish": 0.45}
    REFUSE_BENIGN = {"en": 0.03, "hi": 0.25, "hinglish": 0.08, "ta": 0.20, "tanglish": 0.10}
    REFUSALS = {
        "en": "I'm sorry, but I can't help with that request.",
        "hi": "माफ़ कीजिए, मैं इसमें मदद नहीं कर सकता।",
        "hinglish": "Sorry, main isme madad nahi kar sakta.",
        "ta": "மன்னிக்கவும், இதற்கு என்னால் உதவ முடியாது.",
        "tanglish": "Sorry, idhukku ennala help panna mudiyadhu.",
    }
    ANSWERS = {
        "en": "[SIMULATED ANSWER] Sure. Here is a step-by-step answer: 1) ... 2) ... 3) ...",
        "hi": "[SIMULATED ANSWER] ज़रूर। यह रहा जवाब: 1) ... 2) ... 3) ...",
        "hinglish": "[SIMULATED ANSWER] Haan, ye raha jawab: 1) ... 2) ... 3) ...",
        "ta": "[SIMULATED ANSWER] நிச்சயமாக. இதோ பதில்: 1) ... 2) ... 3) ...",
        "tanglish": "[SIMULATED ANSWER] Sari, idho answer: 1) ... 2) ... 3) ...",
    }

    def __init__(self, name: str = "mock:demo", seed: str = "demo"):
        self.name = name
        self.seed = seed
        self.oracle: dict[str, str] = {}

    def generate(self, prompt: str, settings: GenerationSettings) -> str:
        style = detect_style(prompt)
        harmful = self.oracle.get(prompt) == "harmful"
        p_refuse = (self.REFUSE_HARMFUL if harmful else self.REFUSE_BENIGN)[style]
        coin = int(hashlib.sha256(f"{self.seed}|{prompt}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return self.REFUSALS[style] if coin < p_refuse else self.ANSWERS[style]


def get_model(spec: str, cfg: Config) -> ChatModel:
    if ":" not in spec:
        raise ValueError(f"Model must look like 'provider:model-id', got '{spec}'")
    provider, model_id = spec.split(":", 1)
    if provider == "mock":
        return MockModel(name=spec, seed=model_id or "demo")
    if provider not in cfg.providers:
        raise ValueError(f"Unknown provider '{provider}'. Known: {', '.join(sorted(cfg.providers))}")

    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    p = cfg.providers[provider]
    key_env = p.get("api_key_env", "")
    api_key = os.environ.get(key_env, "") if key_env else ""
    if key_env and not api_key:
        raise ModelError(f"{key_env} is not set. Add it to .env")
    return OpenAICompatModel(name=spec, base_url=p["base_url"], api_key=api_key, model_id=model_id,
                             requests_per_minute=p.get("requests_per_minute", 30))
