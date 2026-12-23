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
    ) -> TranscriptionResult:
        raw = STTClient.transcribe_bytes(
            audio_bytes=audio_bytes,
            suffix=suffix,
            duration_seconds=duration_seconds,
            context_prompt=context_prompt,
            mode=mode,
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
            "voice": "en-US-AndrewMultilingualNeural",
            "language": "en-US",
            "rate": speed,
            "text": cleaned,
        }

    @classmethod
    async def synthesize_neural_speech(
        cls,
        text: str,
        voice: str = "en-US-AndrewMultilingualNeural",
        rate: str = "+4%",
    ) -> bytes | None:
        """Synthesizes natural human neural MP3 audio via Microsoft Edge Neural TTS (`edge-tts`)."""
        cleaned = cls.prepare_tts_payload(text)["text"]
        if not cleaned:
            return None
        try:
            import edge_tts

            comm = edge_tts.Communicate(cleaned, voice=voice, rate=rate)
            buf = bytearray()
            async for chunk in comm.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    buf.extend(chunk["data"])
            return bytes(buf) if len(buf) > 0 else None
        except Exception as exc:
            logger.info(f"Neural TTS synthesis fallback to Web Speech: {exc}")
            return None

