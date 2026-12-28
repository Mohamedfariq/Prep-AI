"""
Module 6: Speech-to-Text & Delivery Proxy Analyzer.
Uses local faster-whisper (`small`, int8, CPU) when installed, or Groq Whisper
(`whisper-large-v3-turbo`) / OpenAI Whisper via HTTP API when configured, and
deterministically computes WPM, filler rate, and hesitation proxy metrics.
"""

from difflib import SequenceMatcher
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
        deepgram_key = (os.getenv("DEEPGRAM_API_KEY") or settings.deepgram_api_key or "").strip()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()
        return bool(deepgram_key or groq_key or openai_key)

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
    _deepgram_exhausted: bool = False

    _NON_NAME_WORDS = {
        "a", "an", "and", "am", "are", "as", "at", "audible", "basically", "branch", "building",
        "checking", "college", "computer", "confident", "currently", "data", "developer", "doing",
        "engineer", "engineering", "final", "fine", "from", "good", "graduated", "graduating",
        "happy", "hello", "here", "hey", "hi", "in", "interested", "into", "is", "it", "just",
        "my", "name", "of", "okay", "ok", "practicing", "project", "pursuing", "ready", "really",
        "science", "self", "software", "sorry", "speaking", "student", "studying", "tech", "test",
        "testing", "the", "third", "fourth", "this", "very", "well", "with", "working", "year",
    }

    _TECH_CORRECTIONS: tuple[tuple[str, str], ...] = (
        (r"\bbig\s+(?:oh|o)(?:\s+of|\s+notation)?\b", "Big-O"),
        (r"\btime\s+complex\s+city\b", "time complexity"),
        (r"\bspace\s+complex\s+city\b", "space complexity"),
        (r"\bdeep\s+first\s+search\b", "depth-first search"),
        (r"\bbread(?:th)?\s+first\s+search\b", "breadth-first search"),
        (r"\b(?:dykstra|dixtra|digestra|dekstra)(?:'?s)?\b", "Dijkstra"),
        (r"\bmy\s+(?:sequel|skull|school)\b", "MySQL"),
        (r"\bpost\s*(?:gres|gray|grace)(?:\s*ql)?\b", "PostgreSQL"),
        (r"\bfast\s+a\.?p\.?i\.?\b", "FastAPI"),
        (r"\b(?:one|1)\s+(?:and|n)\s*f\b", "1NF"),
        (r"\b(?:two|2)\s+(?:and|n)\s*f\b", "2NF"),
        (r"\b(?:three|3)\s+(?:and|n)\s*f\b", "3NF"),
        (r"\bb\.?\s*c\.?\s*n\.?\s*f\.?\b", "BCNF"),
        (r"\bbinary\s+search\s+three\b", "binary search tree"),
        (r"\blink\s+list\b", "linked list"),
        (r"\barray\s+list\b", "ArrayList"),
        (r"\bback\s+tracking\b", "backtracking"),
        (r"\bdynamic\s+program\b", "dynamic programming"),
    )

    @classmethod
    def _phonetic_key(cls, word: str) -> str:
        w = re.sub(r"[^a-z]", "", (word or "").lower())
        if not w:
            return ""
        w = w.replace("ph", "f").replace("gh", "g").replace("kh", "k").replace("sh", "s").replace("ch", "c")
        w = w.replace("th", "t").replace("dh", "t").replace("qu", "k").replace("q", "k").replace("c", "k")
        w = w.replace("w", "v").replace("z", "s").replace("x", "ks")
        w = re.sub(r"([a-z])\1+", r"\1", w)
        # Keep leading character + consonant skeleton for accent-invariant name matching
        first = w[0]
        rest = re.sub(r"[aeiouy]+", "", w[1:])
        return first + rest

    @classmethod
    def _name_match_score(cls, spoken: str, target: str) -> float:
        s = re.sub(r"[^a-z]", "", (spoken or "").lower())
        t = re.sub(r"[^a-z]", "", (target or "").lower())
        if not s or not t:
            return 0.0
        if s == t:
            return 1.0
        seq_ratio = SequenceMatcher(None, s, t).ratio()
        pk_s = cls._phonetic_key(s)
        pk_t = cls._phonetic_key(t)
        pk_ratio = SequenceMatcher(None, pk_s, pk_t).ratio() if pk_s and pk_t else 0.0
        return max(seq_ratio, pk_ratio)

    @classmethod
    def _acronym_letter_group(cls, ch: str) -> str:
        c = ch.upper()
        if c in {"B", "C", "D", "E", "G", "P", "T", "V", "Z"}:
            return "EE"  # /i:/ rhyme group (e.g., P-S-G <-> B-S-T <-> P-S-C)
        if c in {"F", "L", "M", "N", "S", "X"}:
            return "EH"  # /ɛ/ onset group
        if c in {"A", "H", "J", "K"}:
            return "AY"
        if c in {"I", "Y"}:
            return "AI"
        if c in {"Q", "U", "W"}:
            return "YU"
        return c

    @classmethod
    def _acronym_rhyme_match(cls, spoken: str, target_acr: str) -> bool:
        s = re.sub(r"[^A-Za-z]", "", spoken or "").upper()
        t = re.sub(r"[^A-Za-z]", "", target_acr or "").upper()
        if not s or not t or abs(len(s) - len(t)) > 1 or len(s) < 2:
            return False
        if s == t:
            return True
        g_s = [cls._acronym_letter_group(c) for c in s]
        g_t = [cls._acronym_letter_group(c) for c in t]
        if len(g_s) == len(g_t):
            matches = sum(1 for a, b in zip(g_s, g_t) if a == b)
            return matches >= len(g_t) - 1 and (matches / len(g_t)) >= 0.66
        # Handle slight missing/extra middle vowel letter (e.g. PG vs PSG)
        return SequenceMatcher(None, "".join(g_s), "".join(g_t)).ratio() >= 0.75

    @classmethod
    def align_known_entities(
        cls,
        transcript: str,
        known_entities: dict[str, Any] | None = None,
    ) -> str:
        """
        Deterministically corrects phonetic ASR slips for known interview entities
        (candidate's DB name during self-intro, college acronyms adjacent to college words,
        and common CS/DSA homophones) without altering unrelated English words.
        """
        text = (transcript or "").strip()
        if not text:
            return ""

        for pat, repl in cls._TECH_CORRECTIONS:
            text = re.sub(pat, repl, text, flags=re.IGNORECASE)

        entities = known_entities or {}
        user_name = re.sub(r"\s+", " ", str(entities.get("user_name") or "")).strip()
        name_parts = [p for p in re.split(r"\s+", user_name) if len(re.sub(r"[^A-Za-z]", "", p)) >= 3]

        if user_name and name_parts:
            intro_re = re.compile(
                r"\b(my\s+name\s+is|my\s+self|myself|i\s+am|i'm|this\s+is|call\s+me)\s+([A-Za-z][A-Za-z'-]*(?:\s+[A-Za-z][A-Za-z'-]*)?)",
                flags=re.IGNORECASE,
            )

            def _replace_intro(match: re.Match) -> str:
                prefix = match.group(1)
                candidate_span = match.group(2)
                tokens = candidate_span.split()
                if not tokens:
                    return match.group(0)

                first_low = re.sub(r"[^a-z]", "", tokens[0].lower())
                if first_low in cls._NON_NAME_WORDS:
                    return match.group(0)

                # Try 2-word full-name match first when user_name has >= 2 tokens
                if len(tokens) >= 2 and len(name_parts) >= 2:
                    second_low = re.sub(r"[^a-z]", "", tokens[1].lower())
                    if second_low not in cls._NON_NAME_WORDS:
                        full_score = cls._name_match_score("".join(tokens[:2]), "".join(name_parts))
                        part0_score = max(cls._name_match_score(tokens[0], np) for np in name_parts)
                        part1_score = max(cls._name_match_score(tokens[1], np) for np in name_parts)
                        # Also replace "Norman Fariq" / "Mohammad Farik" when family/given name matches strongly
                        if (
                            full_score >= 0.62
                            or (part0_score >= 0.62 and part1_score >= 0.62)
                            or part1_score >= 0.78
                        ):
                            return f"{prefix} {user_name}"

                # Check single token OR trailing second token matching any name part
                if len(tokens) >= 2:
                    second_low = re.sub(r"[^a-z]", "", tokens[1].lower())
                    if second_low not in cls._NON_NAME_WORDS:
                        best_p1 = max(name_parts, key=lambda np: cls._name_match_score(tokens[1], np))
                        if cls._name_match_score(tokens[1], best_p1) >= 0.68:
                            clean_p1 = best_p1.title() if len(name_parts) > 1 else user_name.title()
                            return f"{prefix} {tokens[0]} {clean_p1}"

                best_part = max(name_parts, key=lambda np: cls._name_match_score(tokens[0], np))
                best_score = cls._name_match_score(tokens[0], best_part)
                if best_score >= 0.62:
                    replaced_first = user_name.title() if len(name_parts) == 1 else best_part.title()
                    trailing = f" {' '.join(tokens[1:])}" if len(tokens) > 1 else ""
                    return f"{prefix} {replaced_first}{trailing}"
                return match.group(0)

            text = intro_re.sub(_replace_intro, text)

        # Align college acronyms (e.g. 'BST College' / 'P.S.G. Institute' -> 'PSG College') ONLY near institution words
        college_acrs = [str(a).strip() for a in (entities.get("college_acronyms") or []) if len(str(a).strip()) >= 2]
        if college_acrs:
            college_ctx_re = re.compile(
                r"\b([A-Za-z](?:\.?[A-Za-z]){1,5}\.?)\s+(College|Institute|University|Tech|Technology|Campus|School)\b",
                flags=re.IGNORECASE,
            )

            def _replace_college_acr(m: re.Match) -> str:
                spoken_tok = m.group(1)
                suffix_word = m.group(2)
                for acr in college_acrs:
                    if cls._acronym_rhyme_match(spoken_tok, acr):
                        return f"{acr} {suffix_word}"
                return m.group(0)

            text = college_ctx_re.sub(_replace_college_acr, text)

        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _build_prompt(cls, context_prompt: str | None = None) -> str:
        # Groq Whisper enforces a strict <= 896-character limit on `prompt`.
        # Place candidate name, college, and domain hints FIRST so they are never truncated.
        extra = re.sub(r"\s+", " ", (context_prompt or "")).strip()[:280]
        combined = f"{extra}. {DEFAULT_TECHNICAL_STT_PROMPT}" if extra else DEFAULT_TECHNICAL_STT_PROMPT
        if len(combined) <= 820:
            return combined
        return combined[:820].rsplit(" ", 1)[0].strip()

    @classmethod
    def _build_deepgram_keyterms(
        cls,
        context_prompt: str | None = None,
        known_entities: dict[str, Any] | None = None,
    ) -> list[str]:
        """Builds plain-string keyterm boosting list for Deepgram Nova-3 (no weights/suffixes)."""
        terms: list[str] = []
        entities = known_entities or {}
        user_name = re.sub(r"\s+", " ", str(entities.get("user_name") or "")).strip()
        if user_name:
            terms.append(user_name)
            for p in user_name.split():
                if len(p) >= 3:
                    terms.append(p)
        for kt in (entities.get("keyterms") or []):
            clean_kt = re.sub(r"\s+", " ", str(kt or "")).strip()
            if clean_kt and len(clean_kt) <= 60:
                terms.append(clean_kt)
        if context_prompt:
            # Extract capitalized proper nouns/terms if passed without structured entities
            for token in re.findall(r"\b[A-Z][A-Za-z0-9.+#-]{2,24}\b", context_prompt):
                if token.lower() not in cls._NON_NAME_WORDS:
                    terms.append(token)
        terms.extend([
            "Big-O", "Dijkstra", "PostgreSQL", "FastAPI", "React", "TypeScript",
            "1NF", "2NF", "3NF", "BCNF", "hashmap", "binary search tree",
            "backtracking", "dynamic programming", "B.Tech", "CGPA",
        ])
        deduped = list(dict.fromkeys(t for t in terms if t))
        return deduped[:40]

    @classmethod
    def _mime_for_suffix(cls, suffix: str) -> str:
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
        return mime_map.get(ext.lower(), "audio/webm")

    @classmethod
    def _transcribe_via_deepgram(
        cls,
        audio_bytes: bytes,
        suffix: str,
        duration_seconds: float | None,
        context_prompt: str | None = None,
        known_entities: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Primary cloud STT using Deepgram Nova-3 with Keyterm Prompting for names & CS jargon."""
        settings = get_settings()
        dg_key = (os.getenv("DEEPGRAM_API_KEY") or settings.deepgram_api_key or "").strip()
        if not dg_key or cls._deepgram_exhausted:
            return None

        mime_type = cls._mime_for_suffix(suffix)
        keyterms = cls._build_deepgram_keyterms(context_prompt, known_entities)
        params: list[tuple[str, str]] = [
            ("model", "nova-3"),
            ("language", "en"),
            ("smart_format", "true"),
            ("punctuate", "true"),
            ("utterances", "true"),
        ]
        for kt in keyterms:
            params.append(("keyterm", kt))

        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    "https://api.deepgram.com/v1/listen",
                    headers={
                        "Authorization": f"Token {dg_key}",
                        "Content-Type": mime_type,
                    },
                    params=params,
                    content=audio_bytes,
                )
            if resp.status_code != 200:
                err_txt = resp.text[:200]
                logger.warning(f"deepgram-nova-3 error {resp.status_code}: {err_txt}")
                if resp.status_code in (401, 402, 403):
                    cls._deepgram_exhausted = True
                return None

            payload = resp.json()
            results = payload.get("results") or {}
            alt = ((results.get("channels") or [{}])[0].get("alternatives") or [{}])[0]
            raw_transcript = alt.get("transcript") or ""
            transcript = cls._clean_transcript(raw_transcript)

            segments: list[dict[str, Any]] = []
            last_end = 0.0
            pause_count = 0
            for utt in (results.get("utterances") or []):
                u_text = cls._clean_transcript(utt.get("transcript") or "")
                if not u_text:
                    continue
                u_start = float(utt.get("start") or 0.0)
                u_end = float(utt.get("end") or u_start)
                if last_end > 0.0 and (u_start - last_end) >= 1.2:
                    pause_count += 1
                last_end = u_end
                segments.append({
                    "start": round(u_start, 2),
                    "end": round(u_end, 2),
                    "text": u_text,
                })

            if not segments:
                # Derive pause count from word-level gaps when utterances are omitted
                for w in (alt.get("words") or []):
                    w_start = float(w.get("start") or 0.0)
                    w_end = float(w.get("end") or w_start)
                    if last_end > 0.0 and (w_start - last_end) >= 1.2:
                        pause_count += 1
                    last_end = w_end

            if transcript:
                transcript = cls.align_known_entities(transcript, known_entities)

            meta_dur = float((payload.get("metadata") or {}).get("duration") or 0.0)
            effective_dur = duration_seconds or meta_dur or last_end or 0.0
            delivery = cls.analyze_delivery(
                transcript=transcript,
                duration_seconds=float(effective_dur or 0.0),
                pause_count=pause_count,
            )
            return {
                "available": True,
                "engine": "deepgram-nova-3",
                "transcript": transcript,
                "segments": segments,
                "delivery": delivery,
            }
        except Exception as e:
            logger.warning(f"deepgram-nova-3 transcription request failed: {e}")
            return None

    @classmethod
    def _transcribe_via_groq_or_openai(
        cls,
        audio_bytes: bytes,
        suffix: str,
        duration_seconds: float | None,
        context_prompt: str | None = None,
        mode: str = "final",
        known_entities: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        settings = get_settings()
        groq_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
        openai_key = (os.getenv("OPENAI_API_KEY") or settings.openai_api_key or "").strip()

        providers = []
        if groq_key and groq_key.startswith("gsk_"):
            if mode == "live":
                # Live preview prioritizes <350ms latency
                providers.append((
                    "groq-whisper-large-v3-turbo",
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    groq_key,
                    "whisper-large-v3-turbo",
                ))
            else:
                # Final turn transcript prioritizes highest name & accent accuracy (`whisper-large-v3` first)
                providers.append((
                    "groq-whisper-large-v3",
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    groq_key,
                    "whisper-large-v3",
                ))
                providers.append((
                    "groq-whisper-large-v3-turbo",
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    groq_key,
                    "whisper-large-v3-turbo",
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

                if transcript:
                    transcript = cls.align_known_entities(transcript, known_entities)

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
        known_entities: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Transcribes an uploaded audio clip using Groq Whisper (`whisper-large-v3` for high-accuracy final /
        `whisper-large-v3-turbo` for live captions) or local faster-whisper, primed with candidate name,
        college, resume vocabulary, and deterministic entity alignment.
        """
        # Prefer Deepgram Nova-3 first when DEEPGRAM_API_KEY is set (fast + keyterm boosting for Indian names & CS terms),
        # then Groq/OpenAI Whisper, then local CPU `faster-whisper`.
        dg_res = cls._transcribe_via_deepgram(
            audio_bytes=audio_bytes,
            suffix=suffix,
            duration_seconds=duration_seconds,
            context_prompt=context_prompt,
            known_entities=known_entities,
        )
        if dg_res is not None:
            return dg_res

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
                known_entities=known_entities,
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

                transcript = cls.align_known_entities(" ".join(text_parts).strip(), known_entities)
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
            known_entities=known_entities,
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
