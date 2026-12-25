"""
Module 6: Speech-to-Text & Delivery Proxy Analyzer.
Uses local faster-whisper (`small`, int8, CPU) when installed, or Groq Whisper
(`whisper-large-v3-turbo`) / OpenAI Whisper via HTTP API when configured, and
deterministically computes WPM, filler rate, and hesitation proxy metrics.
"""

import logging
import os
import re
import tempfile
from typing import Any
import httpx

from app.config.settings import get_settings

logger = logging.getLogger("uvicorn")

FILLER_PATTERNS = [
    r"\bum+\b",
    r"\buh+\b",
    r"\bah+\b",
    r"\ber+\b",
    r"\byou know\b",
    r"\bi mean\b",
    r"\bbasically\b",
    r"\bactually\b",
    r"\bsort of\b",
    r"\bkind of\b",
    r"\bliterally\b",
]


DEFAULT_TECHNICAL_STT_PROMPT = (
    "Technical software engineering interview in English. Proper nouns, colleges, and CS terms: "
    "IIT, NIT, IIIT, VIT, SRM, BITS, Anna University, B.Tech, B.E., M.Tech, CSE, IT, CGPA, final-year project, "
    "DSA, Big-O, O(1), O(N), O(log N), O(N log N), array, linked list, stack, queue, monotonic stack, "
    "hash map, binary tree, BST, trie, heap, graph, BFS, DFS, Dijkstra, dynamic programming, memoization, tabulation, "
    "DBMS, SQL, ACID, MVCC, B-Tree, B+Tree, 1NF, 2NF, 3NF, BCNF, normalization, indexing, join, "
    "OOP, SOLID, polymorphism, inheritance, encapsulation, abstraction, vtable, mutex, semaphore, deadlock, "
    "operating system, virtual memory, TLB, paging, context switch, TCP, UDP, HTTP, HTTPS, TLS, DNS, "
    "React, TypeScript, Python, Java, C++, FastAPI, PostgreSQL, Redis, Docker, Kubernetes, microservices."
)

SILENCE_HALLUCINATIONS = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thank you for watching",
    "thank you for watching.",
    "you",
    "bye",
    "bye.",
    "subtitles by the amara.org community",
}


class STTClient:
    """Turn-based speech transcription and deterministic speech delivery telemetry."""

    _model: Any = None
    _tried_load: bool = False

    @classmethod
    def _get_model(cls):
        if not cls._tried_load:
            cls._tried_load = True
            try:
                from faster_whisper import WhisperModel

                cls._model = WhisperModel("small", device="cpu", compute_type="int8")
                logger.info("Loaded faster-whisper small (int8, CPU) model.")
            except Exception as e:
                logger.info(f"faster-whisper not installed ({e}). Cloud Whisper / browser fallback ready.")
                cls._model = None
        return cls._model

    @classmethod
    def is_available(cls) -> bool:
        if cls._get_model() is not None:
            return True
        settings = get_settings()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()
        return bool(groq_key or openai_key)

    @classmethod
    def _clean_transcript(cls, raw_text: str) -> str:
        clean = re.sub(r"\s+", " ", (raw_text or "")).strip()
        if not clean:
            return ""
        if clean.lower() in SILENCE_HALLUCINATIONS:
            return ""
        # Strip spurious trailing "Thank you." / "Thanks for watching." hallucinated on trailing silence
        clean = re.sub(
            r"(?:[\s,]+(?:thank you for watching|thanks for watching|thank you))+\.?$",
            "",
            clean,
            flags=re.IGNORECASE,
        ).strip()
        return clean

    _openai_exhausted: bool = False

    @classmethod
    def _build_prompt(cls, context_prompt: str | None = None) -> str:
        # Groq Whisper enforces a strict <= 896-character limit on `prompt`.
        extra = re.sub(r"\s+", " ", (context_prompt or "")).strip()[:260]
        combined = f"{extra} | {DEFAULT_TECHNICAL_STT_PROMPT}" if extra else DEFAULT_TECHNICAL_STT_PROMPT
        if len(combined) <= 820:
            return combined
        return combined[:820].rsplit(" ", 1)[0].strip()

    @classmethod
    def _transcribe_via_groq_or_openai(
        cls,
        audio_bytes: bytes,
        suffix: str,
        duration_seconds: float | None,
        context_prompt: str | None = None,
        mode: str = "final",
    ) -> dict[str, Any] | None:
        settings = get_settings()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()

        providers = []
        if groq_key and groq_key.startswith("gsk_"):
            # `whisper-large-v3-turbo` is ~5-8x faster (<400ms) while preserving high accuracy via `initial_prompt`;
            # keep `whisper-large-v3` only as cloud fallback on final mode.
            providers.append((
                "groq-whisper-large-v3-turbo",
                "https://api.groq.com/openai/v1/audio/transcriptions",
                groq_key,
                "whisper-large-v3-turbo",
            ))
            if mode != "live":
                providers.append((
                    "groq-whisper-large-v3",
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    groq_key,
                    "whisper-large-v3",
                ))
        if openai_key and openai_key.startswith("sk-") and not cls._openai_exhausted:
            providers.append((
                "openai-whisper-1",
                "https://api.openai.com/v1/audio/transcriptions",
                openai_key,
                "whisper-1",
            ))

        ext = suffix if suffix.startswith(".") else f".{suffix}"
        mime_map = {
            ".webm": "audio/webm",
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
            ".ogg": "audio/ogg",
            ".m4a": "audio/mp4",
            ".mp4": "audio/mp4",
            ".aac": "audio/aac",
        }
        mime_type = mime_map.get(ext.lower(), "audio/webm")
        prompt_text = cls._build_prompt(context_prompt)

        for engine_label, url, api_key, model_name in providers:
            try:
                files = {
                    "file": (f"speech{ext}", audio_bytes, mime_type),
                }
                data = {
                    "model": model_name,
                    "language": "en",
                    "temperature": "0",
                    "prompt": prompt_text,
                    "response_format": "verbose_json",
                }
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(
                        url,
                        headers={"Authorization": f"Bearer {api_key}"},
                        files=files,
                        data=data,
                    )
                if resp.status_code != 200:
                    err_txt = resp.text[:200]
                    logger.warning(f"{engine_label} error {resp.status_code}: {err_txt}")
                    if engine_label == "openai-whisper-1" and resp.status_code in (401, 429) and "insufficient_quota" in err_txt:
                        cls._openai_exhausted = True
                    continue

                payload = resp.json()
                transcript = cls._clean_transcript(payload.get("text") or "")
                raw_segments = payload.get("segments") or []

                segments = []
                last_end = 0.0
                pause_count = 0
                for seg in raw_segments:
                    # Skip Whisper segments flagged with high no_speech_prob
                    if float(seg.get("no_speech_prob") or 0.0) > 0.78:
                        continue
                    seg_text = cls._clean_transcript(seg.get("text") or "")
                    if not seg_text:
                        continue
                    s_start = float(seg.get("start") or 0.0)
                    s_end = float(seg.get("end") or s_start)
                    if last_end > 0.0 and (s_start - last_end) >= 1.2:
                        pause_count += 1
                    last_end = s_end
                    segments.append({
                        "start": round(s_start, 2),
                        "end": round(s_end, 2),
                        "text": seg_text,
                    })

                if not transcript and segments:
                    transcript = " ".join(s["text"] for s in segments).strip()

                effective_dur = duration_seconds or float(payload.get("duration") or last_end or 0.0)
                delivery = cls.analyze_delivery(
                    transcript=transcript,
                    duration_seconds=float(effective_dur or 0.0),
                    pause_count=pause_count,
                )
                return {
                    "available": True,
                    "engine": engine_label,
                    "transcript": transcript,
                    "segments": segments,
                    "delivery": delivery,
                }
            except Exception as e:
                logger.warning(f"{engine_label} transcription request failed: {e}")

        return None

    @classmethod
    def transcribe_bytes(
        cls,
        audio_bytes: bytes,
        suffix: str = ".webm",
        duration_seconds: float | None = None,
        context_prompt: str | None = None,
        mode: str = "final",
    ) -> dict[str, Any]:
        """
        Transcribes an uploaded audio clip using local faster-whisper (when installed) or
        Groq Whisper (`whisper-large-v3` for high-accuracy final / `whisper-large-v3-turbo` for live captions)
        primed with CS/DSA interview vocabulary (`temperature=0`, `initial_prompt`).
        """
        # Prefer fast cloud Whisper (`whisper-large-v3-turbo`, ~300ms) when Groq/OpenAI key is configured,
        # falling back to local CPU `faster-whisper` only if cloud STT is unavailable or unconfigured.
        settings = get_settings()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()
        if (groq_key and groq_key.startswith("gsk_")) or (openai_key and openai_key.startswith("sk-")):
            cloud_res = cls._transcribe_via_groq_or_openai(
                audio_bytes=audio_bytes,
                suffix=suffix,
                duration_seconds=duration_seconds,
                context_prompt=context_prompt,
                mode=mode,
            )
            if cloud_res is not None:
                return cloud_res

        model = cls._get_model()
        prompt_text = cls._build_prompt(context_prompt)
        if model is not None:
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(audio_bytes)
                    tmp_path = tmp.name

                raw_segments, info = model.transcribe(
                    tmp_path,
                    beam_size=1 if mode == "live" else 2,
                    vad_filter=True,
                    language="en",
                    initial_prompt=prompt_text,
                    condition_on_previous_text=False,
                )
                segments = []
                text_parts = []
                last_end = 0.0
                pause_count = 0

                for seg in raw_segments:
                    seg_text = cls._clean_transcript(seg.text or "")
                    if not seg_text:
                        continue
                    gap = max(0.0, float(seg.start) - last_end)
                    if last_end > 0.0 and gap >= 1.2:
                        pause_count += 1
                    last_end = float(seg.end)
                    segments.append({
                        "start": round(float(seg.start), 2),
                        "end": round(float(seg.end), 2),
                        "text": seg_text,
                    })
                    text_parts.append(seg_text)

                transcript = " ".join(text_parts).strip()
                effective_duration = duration_seconds or getattr(info, "duration", 0.0) or last_end
                delivery = cls.analyze_delivery(
                    transcript=transcript,
                    duration_seconds=float(effective_duration or 0.0),
                    pause_count=pause_count,
                )
                return {
                    "available": True,
                    "engine": "faster-whisper-small-int8",
                    "transcript": transcript,
                    "segments": segments,
                    "delivery": delivery,
                }
            except Exception as e:
                logger.warning(f"faster-whisper transcription failed: {e}")
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass

        # Cloud Whisper fallback (Groq whisper-large-v3 / turbo -> OpenAI whisper-1)
        cloud_res = cls._transcribe_via_groq_or_openai(
            audio_bytes=audio_bytes,
            suffix=suffix,
            duration_seconds=duration_seconds,
            context_prompt=context_prompt,
            mode=mode,
        )
        if cloud_res is not None:
            return cloud_res

        return {
            "available": False,
            "engine": "browser_fallback",
            "transcript": "",
            "segments": [],
            "delivery": cls.analyze_delivery("", duration_seconds or 0.0),
            "message": "No server STT engine responded; use live captions or type response.",
        }

    @classmethod
    def analyze_delivery(
        cls,
        transcript: str,
        duration_seconds: float,
        pause_count: int = 0,
    ) -> dict[str, Any]:
        """
        Deterministically computes speech delivery proxy metrics from transcript + duration.
        """
        clean = (transcript or "").strip()
        words = re.findall(r"\b[\w']+\b", clean)
        word_count = len(words)

        duration_sec = max(1.0, float(duration_seconds or 0.0)) if word_count > 0 else float(duration_seconds or 0.0)
        wpm = round((word_count / duration_sec) * 60.0, 1) if duration_sec > 0 and word_count > 0 else 0.0

        lower_text = clean.lower()
        filler_count = 0
        fillers_found: list[str] = []
        for pat in FILLER_PATTERNS:
            matches = re.findall(pat, lower_text)
            if matches:
                filler_count += len(matches)
                fillers_found.extend(matches[:3])

        filler_rate = round((filler_count / word_count) * 100.0, 1) if word_count > 0 else 0.0

        pace_score = 100.0
        if wpm > 0:
            if wpm < 90:
                pace_score = max(50.0, 100.0 - (90.0 - wpm) * 0.8)
            elif wpm > 185:
                pace_score = max(55.0, 100.0 - (wpm - 185.0) * 0.6)
        else:
            pace_score = 0.0

        penalty = min(40.0, filler_rate * 2.5 + pause_count * 4.0)
        clarity_proxy = round(max(0.0, min(100.0, pace_score - penalty)), 1) if word_count > 0 else 0.0

        return {
            "word_count": word_count,
            "duration_seconds": round(float(duration_seconds or 0.0), 1),
            "wpm": wpm,
            "filler_count": filler_count,
            "filler_rate_percent": filler_rate,
            "fillers_sample": list(dict.fromkeys(fillers_found))[:5],
            "hesitation_pauses": pause_count,
            "delivery_proxy_score": clarity_proxy,
            "is_proxy": True,
        }
