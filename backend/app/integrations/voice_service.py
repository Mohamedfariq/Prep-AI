"""
Modular Voice Interaction Layer (STT & TTS Provider Abstraction).
Allows Speech-to-Text (faster-whisper / Groq Whisper / OpenAI Whisper) and
Text-to-Speech providers to be swapped or upgraded independently from `InterviewEngine`.
"""

from dataclasses import dataclass
import logging
import re
from typing import Any

from app.integrations.stt_client import STTClient

logger = logging.getLogger("uvicorn")


@dataclass
class TranscriptionResult:
    available: bool
    engine: str
    transcript: str
    segments: list[dict[str, Any]]
    delivery: dict[str, Any]
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "available": self.available,
            "engine": self.engine,
            "transcript": self.transcript,
            "segments": self.segments,
            "delivery": self.delivery,
        }
        if self.message:
            out["message"] = self.message
        return out


class VoiceService:
    """Provider-agnostic voice service facade used by WebSocket & REST interview routes."""

    _tts_cache: dict[tuple[str, str], bytes] = {}
    _MAX_TTS_CACHE = 80

    @classmethod
    def stt_status(cls) -> dict[str, Any]:
        return {
            "stt_available": STTClient.is_available(),
            "tts_provider": "web_speech_synthesis_with_barge_in",
            "supported_formats": [".webm", ".wav", ".ogg", ".m4a", ".mp3"],
        }

    @classmethod
    def transcribe_audio(
        cls,
        audio_bytes: bytes,
        suffix: str = ".webm",
        duration_seconds: float | None = None,
        context_prompt: str | None = None,
        mode: str = "final",
        known_entities: dict[str, Any] | None = None,
    ) -> TranscriptionResult:
        raw = STTClient.transcribe_bytes(
            audio_bytes=audio_bytes,
            suffix=suffix,
            duration_seconds=duration_seconds,
            context_prompt=context_prompt,
            mode=mode,
            known_entities=known_entities,
        )
        return TranscriptionResult(
            available=bool(raw.get("available")),
            engine=str(raw.get("engine") or "browser_fallback"),
            transcript=str(raw.get("transcript") or ""),
            segments=list(raw.get("segments") or []),
            delivery=dict(raw.get("delivery") or {}),
            message=raw.get("message"),
        )

    @classmethod
    def prepare_tts_payload(cls, text: str, speed: float = 1.02) -> dict[str, Any]:
        """
        Prepares clean spoken text for neural or client TTS playback (stripping markdown
        and normalizing complexity notation for natural speech cadence).
        """
        cleaned = (
            (text or "")
            .replace("**", "")
            .replace("```", "")
            .replace("`", "")
            .replace("#", "")
            .strip()
        )
        cleaned = re.sub(r"\bO\(([^)]+)\)", r"O of \1", cleaned)
        cleaned = cleaned.replace("->", " to ").replace("=>", " to ")
        return {
            "provider": "edge_neural_with_web_fallback",
            "voice": "en-US-AvaMultilingualNeural",
            "language": "en-US",
            "rate": speed,
            "text": cleaned,
        }

    @classmethod
    async def synthesize_neural_speech(
        cls,
        text: str,
        voice: str = "en-US-AvaMultilingualNeural",
        rate: str = "+4%",
    ) -> bytes | None:
        """Synthesizes consistent natural female neural MP3 audio via Microsoft Edge Neural TTS (`edge-tts`)."""
        import asyncio

        cleaned = cls.prepare_tts_payload(text)["text"]
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            return None

        cache_key = (voice, cleaned)
        if cache_key in cls._tts_cache:
            return cls._tts_cache[cache_key]

        # Longer prompts need >8s on remote edge-tts; try each female voice once with a generous timeout.
        synth_timeout = 14.0 if len(cleaned) <= 280 else 22.0
        candidate_voices = [voice] if voice != "en-US-AvaMultilingualNeural" else [
            "en-US-AvaMultilingualNeural",
            "en-US-AriaNeural",
        ]
        for v_name in candidate_voices:
            try:
                import edge_tts

                async def _synth(selected_voice: str = v_name) -> bytes:
                    comm = edge_tts.Communicate(cleaned, voice=selected_voice, rate=rate)
                    buf = bytearray()
                    async for chunk in comm.stream():
                        if chunk.get("type") == "audio" and chunk.get("data"):
                            buf.extend(chunk["data"])
                    return bytes(buf)

                audio_bytes = await asyncio.wait_for(_synth(), timeout=synth_timeout)
                if len(audio_bytes) > 200:
                    if len(cls._tts_cache) >= cls._MAX_TTS_CACHE:
                        cls._tts_cache.pop(next(iter(cls._tts_cache)), None)
                    cls._tts_cache[cache_key] = audio_bytes
                    return audio_bytes
            except Exception as exc:
                logger.info(f"Neural TTS ({v_name}) notice: {exc}")
        return None

    @classmethod
    async def prefetch_neural_speech(
        cls,
        text: str,
        voice: str = "en-US-AvaMultilingualNeural",
    ) -> None:
        """Best-effort async pre-warm of `_tts_cache` so initial & follow-up audio plays instantly."""
        try:
            if not (text or "").strip():
                return
            await cls.synthesize_neural_speech(text=text, voice=voice)
        except Exception:
            pass

