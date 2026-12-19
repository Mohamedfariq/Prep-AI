import hashlib
import json
import logging
import os
import time
from typing import Any, TypeVar
import httpx
from pydantic import BaseModel

from app.config.settings import get_settings

logger = logging.getLogger("uvicorn")

T = TypeVar("T", bound=BaseModel)


class LLMGateway:
    """
    Unified LLM Gateway adhering to AGENTS.md Section 5.2.
    - Supports Groq (`llama-3.3-70b-versatile`), OpenAI (`gpt-4o-mini`), and local Ollama (`qwen2.5:3b`).
    - When `prefer_local=True` and `prefer_groq=False`, tries Ollama first (fast connect timeout), then Groq/OpenAI.
    - When `prefer_groq=True` (interactive interview mode), tries Groq first, then OpenAI, then Ollama.
    - Enforces Pydantic schema validation with 1 retry on invalid JSON output.
    - Caches structured responses by cache_key when provided.
    - Returns provider, model, latency, and token telemetry for `llm_calls` logging.
    """

    _response_cache: dict[str, dict[str, Any]] = {}
    _MAX_CACHE_SIZE = 500

    @classmethod
    def make_cache_key(cls, scope: str, raw_input: str) -> str:
        normalized = " ".join((raw_input or "").lower().split())
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
        return f"{scope}:{digest}"

    @classmethod
    def _store_cache(cls, key: str, data: dict[str, Any]) -> None:
        if len(cls._response_cache) >= cls._MAX_CACHE_SIZE:
            first_key = next(iter(cls._response_cache))
            cls._response_cache.pop(first_key, None)
        cls._response_cache[key] = data

    @classmethod
    async def _call_openai_compatible(
        cls,
        url: str,
        api_key: str,
        model_name: str,
        provider_name: str,
        prompt: str,
        system_prompt: str,
        schema: type[T],
        temperature: float,
    ) -> tuple[T | None, dict[str, Any]]:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        schema_json = json.dumps(schema.model_json_schema())
        for attempt in range(2):  # 1 retry on invalid output per AGENTS.md §5.2
            retry_note = (
                ""
                if attempt == 0
                else "\nPrevious output was invalid JSON. Return ONLY valid JSON strictly matching the schema."
            )
            payload = {
                "model": model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": f"{system_prompt}{retry_note}\nReturn strict JSON matching schema: {schema_json}",
                    },
                    {"role": "user", "content": prompt},
                ],
                "response_format": {"type": "json_object"},
                "temperature": temperature,
                "max_tokens": 900,
            }
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(url, headers=headers, json=payload)

            if resp.status_code == 200:
                data = resp.json()
                raw_content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})
                try:
                    parsed_json = json.loads(raw_content)
                    validated = schema.model_validate(parsed_json)
                    return validated, {
                        "provider": provider_name,
                        "model": model_name,
                        "prompt_tokens": int(usage.get("prompt_tokens") or max(1, len(prompt) // 4)),
                        "completion_tokens": int(usage.get("completion_tokens") or max(1, len(raw_content) // 4)),
                    }
                except Exception as parse_err:
                    logger.warning(f"{provider_name} invalid JSON attempt {attempt + 1}: {parse_err}")
                    continue
            elif resp.status_code == 429:
                logger.warning(f"{provider_name} returned 429 (quota/rate limit). Falling back.")
                break
            else:
                logger.warning(f"{provider_name} error {resp.status_code}: {resp.text[:200]}. Falling back.")
                break
        return None, {}

    @classmethod
    async def _call_ollama(
        cls,
        base_url: str,
        model_name: str,
        prompt: str,
        system_prompt: str,
        schema: type[T],
        temperature: float,
    ) -> tuple[T | None, dict[str, Any]]:
        ollama_url = f"{base_url.rstrip('/')}/api/generate"
        schema_json = json.dumps(schema.model_json_schema())
        timeout = httpx.Timeout(18.0, connect=1.5)
        for attempt in range(2):
            retry_note = "" if attempt == 0 else "\nPrevious response failed JSON schema validation. Output strict JSON only."
            ollama_payload = {
                "model": model_name,
                "prompt": f"{system_prompt}{retry_note}\nJSON Schema:\n{schema_json}\n\nTask Input:\n{prompt}\n\nReturn ONLY valid JSON.",
                "format": "json",
                "stream": False,
                "options": {"temperature": temperature},
            }
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(ollama_url, json=ollama_payload)
            if resp.status_code != 200:
                logger.warning(f"Ollama returned status {resp.status_code}.")
                break
            body = resp.json()
            raw_resp = body.get("response", "{}")
            try:
                parsed = json.loads(raw_resp)
                validated = schema.model_validate(parsed)
                return validated, {
                    "provider": "ollama",
                    "model": model_name,
                    "prompt_tokens": int(body.get("prompt_eval_count") or max(1, len(prompt) // 4)),
                    "completion_tokens": int(body.get("eval_count") or max(1, len(raw_resp) // 4)),
                }
            except Exception as parse_err:
                logger.warning(f"Ollama invalid JSON attempt {attempt + 1}: {parse_err}")
                continue
        return None, {}

    @classmethod
    async def generate_structured_with_meta(
        cls,
        prompt: str,
        system_prompt: str,
        schema: type[T],
        temperature: float = 0.2,
        prefer_local: bool = False,
        prefer_groq: bool = False,
        cache_key: str | None = None,
    ) -> tuple[T | None, dict[str, Any]]:
        """
        Executes a structured JSON LLM call and returns `(validated_model | None, telemetry_meta)`.
        """
        if cache_key and cache_key in cls._response_cache:
            try:
                cached = schema.model_validate(cls._response_cache[cache_key])
                return cached, {
                    "provider": "cache",
                    "model": "cached",
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "latency_ms": 0,
                    "cached": True,
                }
            except Exception:
                cls._response_cache.pop(cache_key, None)

        settings = get_settings()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()
        has_groq = bool(groq_key and groq_key.startswith("gsk_"))
        has_openai = bool(openai_key and openai_key.startswith("sk-"))

        start_ms = time.perf_counter()

        if prefer_groq:
            order = ["groq", "openai", "ollama"]
        elif prefer_local:
            order = ["ollama", "groq", "openai"]
        else:
            order = ["groq", "openai", "ollama"] if has_groq else ["openai", "ollama", "groq"]

        for backend in order:
            if backend == "groq" and has_groq:
                groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
                for candidate_model in dict.fromkeys([groq_model, "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]):
                    try:
                        res, meta = await cls._call_openai_compatible(
                            url="https://api.groq.com/openai/v1/chat/completions",
                            api_key=groq_key,
                            model_name=candidate_model,
                            provider_name="groq",
                            prompt=prompt,
                            system_prompt=system_prompt,
                            schema=schema,
                            temperature=temperature,
                        )
                        if res is not None:
                            meta["latency_ms"] = int((time.perf_counter() - start_ms) * 1000)
                            if cache_key:
                                cls._store_cache(cache_key, res.model_dump())
                            return res, meta
                    except Exception as e:
                        logger.warning(f"Groq gateway attempt ({candidate_model}) failed: {e}")

            elif backend == "openai" and has_openai:
                try:
                    res, meta = await cls._call_openai_compatible(
                        url="https://api.openai.com/v1/chat/completions",
                        api_key=openai_key,
                        model_name="gpt-4o-mini",
                        provider_name="openai",
                        prompt=prompt,
                        system_prompt=system_prompt,
                        schema=schema,
                        temperature=temperature,
                    )
                    if res is not None:
                        meta["latency_ms"] = int((time.perf_counter() - start_ms) * 1000)
                        if cache_key:
                            cls._store_cache(cache_key, res.model_dump())
                        return res, meta
                except Exception as e:
                    logger.warning(f"OpenAI gateway attempt failed: {e}")

            elif backend == "ollama":
                try:
                    res, meta = await cls._call_ollama(
                        settings.ollama_base_url,
                        settings.ollama_model,
                        prompt,
                        system_prompt,
                        schema,
                        temperature,
                    )
                    if res is not None:
                        meta["latency_ms"] = int((time.perf_counter() - start_ms) * 1000)
                        if cache_key:
                            cls._store_cache(cache_key, res.model_dump())
                        return res, meta
                except Exception as ollama_err:
                    logger.info(f"Ollama local model not reached: {ollama_err}")

        return None, {
            "provider": "deterministic",
            "model": "rule_fallback",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "latency_ms": int((time.perf_counter() - start_ms) * 1000),
        }

    @classmethod
    async def generate_structured(
        cls,
        prompt: str,
        system_prompt: str,
        schema: type[T],
        temperature: float = 0.2,
        prefer_local: bool = False,
        prefer_groq: bool = False,
        cache_key: str | None = None,
    ) -> T | None:
        res, _ = await cls.generate_structured_with_meta(
            prompt=prompt,
            system_prompt=system_prompt,
            schema=schema,
            temperature=temperature,
            prefer_local=prefer_local,
            prefer_groq=prefer_groq,
            cache_key=cache_key,
        )
        return res
