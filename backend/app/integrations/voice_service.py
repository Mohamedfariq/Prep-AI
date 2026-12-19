"""
Modular Voice Interaction Layer (STT & TTS Provider Abstraction).
Allows Speech-to-Text (faster-whisper / Groq Whisper / OpenAI Whisper) and
Text-to-Speech providers to be swapped or upgraded independently from `InterviewEngine`.
"""

from dataclasses import dataclass
from typing import Any

from app.integrations.stt_client import STTClient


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
        Prepares clean spoken text for client TTS playback (stripping markdown symbols
        and keeping natural cadence) so audio never reads markdown syntax aloud.
        """
        cleaned = (
            (text or "")
            .replace("**", "")
            .replace("```", "")
            .replace("`", "")
            .replace("#", "")
            .strip()
        )
        return {
            "provider": "web_speech_api",
            "language": "en-US",
            "rate": speed,
            "text": cleaned,
        }

