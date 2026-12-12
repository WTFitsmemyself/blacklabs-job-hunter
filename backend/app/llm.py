"""Client for the FreeLLMAPI gateway (OpenAI-compatible). Fallback across providers happens inside the gateway;
this client adds retries for slow or malformed answers."""
import asyncio
import json

import httpx

from app.config import settings


BACKOFF = 2  # seconds; tests set this to 0


class LLMUnavailable(Exception):
    pass


class LLMBadOutput(Exception):
    pass


def extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMBadOutput("The model did not return JSON")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMBadOutput("The model returned invalid JSON") from exc


async def chat(messages: list[dict], *, timeout: float = 120) -> str:
    if not settings.freellmapi_base_url or not settings.freellmapi_key:
        raise LLMUnavailable("FreeLLMAPI is not configured. Set FREELLMAPI_BASE_URL and FREELLMAPI_KEY.")
    url = f"{settings.freellmapi_base_url.rstrip('/')}/chat/completions"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.freellmapi_key}"},
                json={"model": "auto", "messages": messages, "temperature": 0},
            )
    except httpx.HTTPError as exc:
        raise LLMUnavailable("The FreeLLMAPI gateway is not reachable") from exc
    if r.status_code != 200:
        raise LLMUnavailable(f"The gateway answered {r.status_code}")
    try:
        return r.json()["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMBadOutput("Unexpected gateway response") from exc


async def chat_json(messages: list[dict], attempts: int = 3) -> dict:
    last: Exception | None = None
    for i in range(attempts):
        try:
            return extract_json(await chat(messages))
        except LLMBadOutput as exc:
            last = exc
            messages = messages + [{"role": "user", "content": "Return only one valid JSON object and nothing else."}]
        except LLMUnavailable as exc:
            last = exc
            await asyncio.sleep(BACKOFF * (i + 1))
    raise last or LLMUnavailable("No answer from the model")
