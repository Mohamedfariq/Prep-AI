"""
Module 6 & Module 17: Adaptive Voice & Text Technical Interview Router.
Provides endpoints for:
- Starting a company-round-specific (or general) interview across all 100+ companies
- Turn-based voice transcription (faster-whisper small int8 CPU) + delivery proxy metrics
- Submitting answers with SSE streaming or standard JSON response
- Running & submitting live coding solutions via Judge0 during CODING_Q
- Finalizing sessions & retrieving past interview sessions
"""

import asyncio
import base64
import json
import logging
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import AsyncSessionLocal, get_db
from app.integrations.judge0_client import Judge0Client, TestCase
from app.integrations.stt_client import STTClient
from app.integrations.voice_service import VoiceService
from app.models.candidate import CandidateProfile
from app.models.interview import InterviewMessage, TechnicalInterview
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.interview_engine.evaluator import TieredInterviewEvaluator
from app.services.interview_engine.service import InterviewEngine
from app.services.interview_engine.state_machine import InterviewOutcome
from app.services.oa_engine.coding_bank import CodingBank
from app.utils.security import decode_access_token

logger = logging.getLogger("uvicorn")

router = APIRouter(prefix="/api/interview", tags=["Module 6 - Technical Interview Simulation"])


class InterviewStartRequest(BaseModel):
    company_id: str | None = Field(None, description="Company slug (e.g., 'amazon', 'google')")
    round_number: int | None = Field(2, ge=1, le=10)
    role: str | None = Field(None, max_length=200)
    category: str | None = Field(
        None,
        description="DSA, Core CS fundamentals, OOP, DBMS, Operating Systems, Computer Networks, Technical project discussion, Mixed technical interview",
    )
    difficulty: str = Field("Adaptive", description="Easy, Medium, Hard, or Adaptive")
    language: str = Field("English", max_length=40)
    interaction_mode: str = Field("voice", description="'voice' or 'text'")
    duration_minutes: int = Field(30, ge=10, le=90)


class InterviewRespondRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=12000)
    input_mode: str = Field("text", description="'voice' or 'text'")
    duration_seconds: float | None = Field(None, ge=0.0, le=1800.0)
    delivery_metrics: dict[str, Any] | None = None


class InterviewRunCodeRequest(BaseModel):
    problem_id: str
    code: str
    language: str = "python"
    custom_input: str | None = None


class InterviewSubmitCodeRequest(BaseModel):
    problem_id: str
    code: str
    language: str = "python"
    voice_explanation: str = ""


@router.post("/start")
async def start_interview(
    payload: InterviewStartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        sess = await InterviewEngine.start_session(
            db=db,
            user_id=user.id,
            company_id=payload.company_id,
            round_number=payload.round_number,
            interaction_mode=payload.interaction_mode,
            duration_minutes=payload.duration_minutes,
            user_name=user.name,
            role=payload.role,
            category=payload.category,
            difficulty=payload.difficulty,
            language=payload.language,
        )
        if str(payload.interaction_mode or "voice").lower() != "text":
            first_prompt = next(
                (m.get("content", "") for m in reversed(sess.get("messages") or []) if m.get("sender") == "interviewer"),
                "",
            )
            if first_prompt:
                asyncio.create_task(VoiceService.prefetch_neural_speech(first_prompt))
        return sess
    except Exception as e:
        logger.error(f"Failed to start interview: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sessions")
async def list_user_interview_sessions(
    company_id: str | None = None,
    round_number: int | None = None,
    limit: int = 20,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(TechnicalInterview).where(TechnicalInterview.user_id == user.id)
    if company_id:
        stmt = stmt.where(TechnicalInterview.company_id == company_id.lower())
    if round_number is not None:
        stmt = stmt.where(TechnicalInterview.round_number == round_number)

    rows = (
        await db.execute(
            stmt.order_by(desc(TechnicalInterview.created_at)).limit(min(50, max(1, limit)))
        )
    ).scalars().all()

    return {
        "stt_server_available": STTClient.is_available(),
        "sessions": [
            {
                "session_id": r.id,
                "company_id": r.company_id,
                "company_name": r.company_name,
                "role": r.role,
                "round_number": r.round_number,
                "round_name": r.round_name,
                "round_type": r.round_type,
                "interaction_mode": r.interaction_mode,
                "status": r.status,
                "current_state": r.current_state,
                "difficulty_level": r.difficulty_level,
                "question_count": r.question_count or 0,
                "max_questions": r.max_questions or 4,
                "duration_minutes": r.duration_minutes or 30,
                "overall_score": r.overall_score or 0.0,
                "technical_score": r.technical_score or 0.0,
                "topic_scores": (r.final_report or {}).get("topic_scores") or {},
                "summary": (r.final_report or {}).get("summary") or "",
                "llm_calls_count": r.llm_calls_count or 0,
                "tokens_used": r.tokens_used or 0,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in rows
        ],
    }


@router.get("/{session_id}")
async def get_interview_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return await InterviewEngine.get_session(db=db, session_id=session_id, user_id=user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


async def _build_stt_context_and_entities(
    db: AsyncSession,
    user: User | None,
    interview: TechnicalInterview | None,
    client_hint: str = "",
) -> tuple[str, dict[str, Any]]:
    parts: list[str] = []
    keyterms: list[str] = []
    college_acronyms: list[str] = []
    entities: dict[str, Any] = {}

    if user and user.name:
        clean_name = user.name.strip()
        # Infer paired given/family name tokens cleanly from email prefix only when it contains DB name
        # (e.g. DB name 'fariq' + email 'mohamedfariq...' -> knows candidate also introduces as 'Mohamed Fariq')
        name_tokens = [p for p in clean_name.split() if len(p) >= 2]
        if len(name_tokens) == 1 and user.email and "@" in user.email:
            local_alpha = re.sub(r"[^a-z]", "", user.email.split("@", 1)[0].lower())
            base_low = re.sub(r"[^a-z]", "", clean_name.lower())
            if base_low and base_low in local_alpha and len(local_alpha) > len(base_low) + 2:
                idx = local_alpha.find(base_low)
                prefix_tok = local_alpha[:idx]
                suffix_tok = local_alpha[idx + len(base_low):]
                extra_tok = prefix_tok if len(prefix_tok) >= 3 else (suffix_tok if len(suffix_tok) >= 3 else "")
                if extra_tok:
                    inferred = (
                        f"{extra_tok.title()} {clean_name.title()}"
                        if prefix_tok == extra_tok
                        else f"{clean_name.title()} {extra_tok.title()}"
                    )
                    clean_name = inferred

        entities["user_name"] = clean_name
        keyterms.append(clean_name)
        keyterms.extend([p for p in clean_name.split() if len(p) >= 3])
        # Natural spoken phrasing helps Whisper preserve proper-name spelling reliably
        parts.append(f"Hi, I am {clean_name}. My name is {clean_name}")

    if user:
        prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user.id))).scalars().first()
        if prof:
            edu_names: list[str] = []
            generic_edu = {"university / college", "college", "university", "school", "n/a", "none"}
            for item in (prof.parsed_education or []):
                if isinstance(item, dict):
                    # Check institution AND degree because resume parsers often place the college name under `degree`
                    for field in ("institution", "school", "college", "university", "degree", "name"):
                        val = str(item.get(field) or "").strip()
                        if val and val.lower() not in generic_edu and not val.lower().startswith("b.e ") and not val.lower().startswith("b.tech "):
                            edu_names.append(val)
                        # Extract uppercase campus acronyms like PSG, IIT, NIT, VIT, SRM, CIT
                        for acr in re.findall(r"\b[A-Z]{2,7}\b", val):
                            if acr not in {"GPA", "CGPA", "HSC", "SSC", "CSE", "ECE", "EEE", "IT", "BE", "ME"}:
                                college_acronyms.append(acr)
                                keyterms.append(acr)
                elif isinstance(item, str) and item.strip().lower() not in generic_edu:
                    edu_names.append(item.strip())
                    for acr in re.findall(r"\b[A-Z]{2,7}\b", item):
                        college_acronyms.append(acr)
                        keyterms.append(acr)

            dedup_edu = list(dict.fromkeys(edu_names))[:3]
            if dedup_edu:
                acrs = list(dict.fromkeys(college_acronyms))[:3]
                entities["college_acronyms"] = acrs
                entities["colleges"] = dedup_edu
                parts.append(f"from {', '.join(dedup_edu[:2])}")
                if acrs:
                    parts.append(f"College: {' '.join(acrs)} College")
                keyterms.extend(dedup_edu[:2])

            skill_names = [str(s) for s in (prof.parsed_skills or []) if isinstance(s, str)][:6]
            if skill_names:
                parts.append(f"Skills: {', '.join(skill_names)}")
                keyterms.extend(skill_names)
            proj_names = [
                str(p.get("name") or p.get("title") or "")
                for p in (prof.parsed_projects or [])
                if isinstance(p, dict) and (p.get("name") or p.get("title"))
            ][:2]
            if proj_names:
                parts.append(f"Projects: {', '.join(proj_names)}")
                keyterms.extend(proj_names)
        if user.branch:
            parts.append(f"Branch: {user.branch}")
            keyterms.append(str(user.branch))
    if interview:
        if interview.company_name:
            parts.append(f"Company: {interview.company_name}")
            keyterms.append(str(interview.company_name))
        if interview.role:
            parts.append(f"Role: {interview.role}")
        curr_q = (interview.session_state or {}).get("current_question") or {}
        q_topics = [str(t) for t in (curr_q.get("topics") or []) if t]
        if q_topics:
            parts.append(f"Topics: {', '.join(q_topics)}")
            keyterms.extend(q_topics)
    if client_hint.strip():
        parts.append(client_hint.strip()[:120])
    # Deduplicate non-empty keyterms preserving order for Deepgram Nova-3 boosting
    entities["keyterms"] = list(dict.fromkeys(kt.strip() for kt in keyterms if kt and kt.strip()))[:32]
    return ". ".join(parts), entities


async def _build_stt_context(
    db: AsyncSession,
    user: User | None,
    interview: TechnicalInterview | None,
    client_hint: str = "",
) -> str:
    ctx, _ = await _build_stt_context_and_entities(db, user, interview, client_hint=client_hint)
    return ctx


@router.post("/{session_id}/tts")
async def synthesize_interviewer_tts(
    session_id: str,
    payload: dict[str, Any] | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Synthesizes human-like neural MP3 voice for interviewer prompts via edge-tts."""
    interview = await db.get(TechnicalInterview, session_id)
    if not interview or interview.user_id != user.id:
        raise HTTPException(status_code=404, detail="Interview session not found")

    text = str((payload or {}).get("text") or "").strip()
    if not text:
        last_msg = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == session_id, InterviewMessage.sender == "interviewer")
                .order_by(desc(InterviewMessage.turn_index))
                .limit(1)
            )
        ).scalars().first()
        text = last_msg.content if last_msg else ""

    voice_name = str((payload or {}).get("voice") or "en-US-AvaMultilingualNeural")
    audio_bytes = await VoiceService.synthesize_neural_speech(text=text, voice=voice_name)
    if not audio_bytes:
        return Response(status_code=204)
    return Response(content=audio_bytes, media_type="audio/mpeg")


@router.post("/{session_id}/transcribe")
async def transcribe_voice_answer(
    session_id: str,
    audio: UploadFile = File(...),
    duration_seconds: float = Form(0.0),
    context_prompt: str = Form(""),
    mode: str = Form("final"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Turn-based & live-snapshot STT via faster-whisper / Groq Whisper (`whisper-large-v3` for final,
    `whisper-large-v3-turbo` for live captions) primed with candidate name, college, and session topics.
    """
    interview = await db.get(TechnicalInterview, session_id)
    if not interview or interview.user_id != user.id:
        raise HTTPException(status_code=404, detail="Interview session not found")

    raw_bytes = await audio.read()
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio clip exceeds 15MB limit")

    session_ctx, known_entities = await _build_stt_context_and_entities(
        db, user, interview, client_hint=context_prompt
    )

    suffix = Path(audio.filename or "recording.webm").suffix or ".webm"
    result = await asyncio.to_thread(
        VoiceService.transcribe_audio,
        raw_bytes,
        suffix,
        duration_seconds if duration_seconds > 0 else None,
        session_ctx,
        "live" if mode == "live" else "final",
        known_entities,
    )
    return result.to_dict()


@router.post("/{session_id}/respond")
async def respond_in_interview(
    session_id: str,
    payload: InterviewRespondRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    delivery_turn = payload.delivery_metrics
    if payload.input_mode == "voice" and not delivery_turn:
        delivery_turn = STTClient.analyze_delivery(
            transcript=payload.answer,
            duration_seconds=payload.duration_seconds or max(4.0, len(payload.answer.split()) / 2.2),
        )

    try:
        updated = await InterviewEngine.process_turn(
            db=db,
            session_id=session_id,
            user_id=user.id,
            answer_text=payload.answer,
            input_mode=payload.input_mode,
            delivery_turn=delivery_turn,
        )
        if str(updated.get("interaction_mode") or "voice") != "text":
            last_iv = next(
                (m.get("content", "") for m in reversed(updated.get("messages") or []) if m.get("sender") == "interviewer"),
                "",
            )
            if last_iv:
                asyncio.create_task(VoiceService.prefetch_neural_speech(last_iv))
        return updated
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{session_id}/respond-stream")
async def respond_in_interview_stream(
    session_id: str,
    payload: InterviewRespondRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    SSE endpoint streaming evaluation metadata and interviewer follow-up response chunks
    per Implementation_Plan.md Module 6 & AGENTS.md §11.
    """
    delivery_turn = payload.delivery_metrics
    if payload.input_mode == "voice" and not delivery_turn:
        delivery_turn = STTClient.analyze_delivery(
            transcript=payload.answer,
            duration_seconds=payload.duration_seconds or max(4.0, len(payload.answer.split()) / 2.2),
        )

    try:
        updated = await InterviewEngine.process_turn(
            db=db,
            session_id=session_id,
            user_id=user.id,
            answer_text=payload.answer,
            input_mode=payload.input_mode,
            delivery_turn=delivery_turn,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    async def event_generator():
        messages = updated.get("messages") or []
        last_msg = messages[-1] if messages else {}
        cand_msgs = [m for m in messages if m.get("sender") == "candidate"]
        last_eval = cand_msgs[-1].get("evaluation", {}) if cand_msgs else {}

        if str(updated.get("interaction_mode") or "voice") != "text" and last_msg.get("sender") == "interviewer" and last_msg.get("content"):
            asyncio.create_task(VoiceService.prefetch_neural_speech(last_msg["content"]))

        yield f"event: evaluation\ndata: {json.dumps(last_eval)}\n\n"

        text = last_msg.get("content", "")
        words = text.split(" ")
        chunk_size = 4
        for i in range(0, len(words), chunk_size):
            piece = " ".join(words[i : i + chunk_size])
            if i + chunk_size < len(words):
                piece += " "
            yield f"event: chunk\ndata: {json.dumps({'text': piece})}\n\n"
            await asyncio.sleep(0.015)

        yield f"event: state\ndata: {json.dumps(updated)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{session_id}/run-code")
async def run_interview_code(
    session_id: str,
    payload: InterviewRunCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    interview = await db.get(TechnicalInterview, session_id)
    if not interview or interview.user_id != user.id:
        raise HTTPException(status_code=404, detail="Interview session not found")

    problem = CodingBank.get_by_id(payload.problem_id)
    if not problem:
        raise HTTPException(status_code=404, detail="Coding problem not found")

    if payload.custom_input is not None:
        test_cases = [
            TestCase(
                input=payload.custom_input,
                expected_output="",
                is_hidden=False,
                weight=1.0,
            )
        ]
    else:
        test_cases = problem.visible_test_cases

    res = await Judge0Client.execute_code(
        code=payload.code,
        language=payload.language,
        test_cases=test_cases,
    )
    out = res.model_dump()
    out["is_custom_input"] = payload.custom_input is not None
    return out


@router.post("/{session_id}/submit-code")
async def submit_interview_code(
    session_id: str,
    payload: InterviewSubmitCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return await InterviewEngine.submit_coding_turn(
            db=db,
            session_id=session_id,
            user_id=user.id,
            problem_id=payload.problem_id,
            code=payload.code,
            language=payload.language,
            voice_explanation=payload.voice_explanation,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{session_id}/hint")
async def request_interview_hint(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return await InterviewEngine.get_hint(db=db, session_id=session_id, user_id=user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{session_id}/finish")
async def finish_interview(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        report = await InterviewEngine.finish_session(db=db, session_id=session_id, user_id=user.id)
        try:
            from app.services.planner.service import PreparationPlanService
            await PreparationPlanService.maybe_regenerate_after_event(
                db=db,
                user_id=user.id,
                company_id=report.get("company_id"),
                trigger_reason="mock_interview_completed",
            )
        except Exception:
            pass
        return report
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{session_id}/answer")
async def submit_interview_answer(
    session_id: str,
    payload: InterviewRespondRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """REST alias matching `/api/interview/{id}/answer` specification."""
    return await respond_in_interview(session_id=session_id, payload=payload, user=user, db=db)


@router.post("/{session_id}/evaluate")
async def evaluate_candidate_answer_only(
    session_id: str,
    payload: InterviewRespondRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Structured 7-dimension JSON evaluation of a candidate response against the active question."""
    interview = await db.get(TechnicalInterview, session_id)
    if not interview or interview.user_id != user.id:
        raise HTTPException(status_code=404, detail="Interview session not found")

    state = interview.session_state or {}
    curr_q = state.get("current_question") or {}
    round_info = state.get("round_info") or {}
    eval_res, meta = await TieredInterviewEvaluator.evaluate_answer(
        question_id=curr_q.get("id", "q"),
        question_prompt=curr_q.get("prompt", ""),
        key_points=curr_q.get("key_points", []),
        answer=payload.answer,
        last_summary=state.get("last_summary", ""),
        round_type=interview.round_type,
        role=interview.role or "Software Development Engineer",
        round_name=interview.round_name or "Technical Interview",
        round_focus=round_info.get("what_is_asked") or "",
        always_use_llm=True,
    )
    out = dict(eval_res)
    if isinstance(out.get("outcome"), InterviewOutcome):
        out["outcome"] = out["outcome"].value
    out["llm_meta"] = meta or {"provider": "deterministic"}
    return out


@router.post("/{session_id}/next-question")
async def get_next_interview_question(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns the active question, state, BKT snapshot, and TTS voice payload."""
    try:
        sess = await InterviewEngine.get_session(db=db, session_id=session_id, user_id=user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    msgs = sess.get("messages") or []
    last_iv = next((m["content"] for m in reversed(msgs) if m.get("sender") == "interviewer"), "")
    return {
        "session_id": session_id,
        "current_state": sess.get("current_state"),
        "difficulty_level": sess.get("difficulty_level"),
        "question_count": sess.get("question_count"),
        "max_questions": sess.get("max_questions"),
        "current_question": sess.get("current_question"),
        "coding_problem": sess.get("coding_problem"),
        "bkt_mastery": sess.get("bkt_mastery") or {},
        "tts": VoiceService.prepare_tts_payload(last_iv),
    }


@router.post("/{session_id}/end")
async def end_interview(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Ends the interview and triggers final evidence-based report generation."""
    return await finish_interview(session_id=session_id, user=user, db=db)


@router.get("/{session_id}/report")
async def get_interview_report(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns the structured performance report (finalizing session if not yet finalized)."""
    interview = await db.get(TechnicalInterview, session_id)
    if not interview or interview.user_id != user.id:
        raise HTTPException(status_code=404, detail="Interview session not found")
    if interview.status != "completed" or not interview.final_report:
        sess = await InterviewEngine.finish_session(db=db, session_id=session_id, user_id=user.id)
    else:
        sess = await InterviewEngine.get_session(db=db, session_id=session_id, user_id=user.id)
    return {
        "session_id": session_id,
        "company_name": sess.get("company_name"),
        "role": sess.get("role"),
        "round_name": sess.get("round_name"),
        "technical_score": sess.get("technical_score"),
        "overall_score": sess.get("overall_score"),
        "report": sess.get("final_report") or {},
    }


@router.get("/{session_id}/transcript")
async def get_interview_transcript(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns persisted conversation messages, transcriptions, evaluations, and delivery proxy metrics."""
    try:
        sess = await InterviewEngine.get_session(db=db, session_id=session_id, user_id=user.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "session_id": session_id,
        "status": sess.get("status"),
        "current_state": sess.get("current_state"),
        "delivery_metrics": sess.get("delivery_metrics") or {},
        "messages": sess.get("messages") or [],
    }


@router.websocket("/ws/{session_id}")
async def interview_realtime_ws(
    websocket: WebSocket,
    session_id: str,
    token: str | None = Query(default=None),
):
    """
    Authenticated WebSocket for real-time voice/text interview turns:
    - Client sends `audio_utterance` (base64 clip -> STT -> adaptive turn -> TTS cue),
      `text_answer`, `interrupt` (barge-in), `repeat_question`, `end_interview`, or `ping`.
    """
    user_id = decode_access_token(token or "")
    if not user_id:
        await websocket.close(code=4401)
        return

    async with AsyncSessionLocal() as ws_db:
        try:
            sess = await InterviewEngine.get_session(db=ws_db, session_id=session_id, user_id=user_id)
        except ValueError:
            await websocket.close(code=4404)
            return

    await websocket.accept()
    last_iv = next(
        (m["content"] for m in reversed(sess.get("messages") or []) if m.get("sender") == "interviewer"),
        "",
    )
    await websocket.send_json({
        "type": "connected",
        "session_id": session_id,
        "voice_status": VoiceService.stt_status(),
        "session": sess,
        "tts": VoiceService.prepare_tts_payload(last_iv),
    })

    active_turn_task: asyncio.Task | None = None

    async def _run_turn(answer_text: str, input_mode: str, duration_sec: float | None, delivery: dict[str, Any] | None):
        try:
            async with AsyncSessionLocal() as turn_db:
                updated = await InterviewEngine.process_turn(
                    db=turn_db,
                    session_id=session_id,
                    user_id=user_id,
                    answer_text=answer_text,
                    input_mode=input_mode,
                    delivery_turn=delivery,
                )
                msgs = updated.get("messages") or []
                last_msg = msgs[-1] if msgs else {}
                cand_msgs = [m for m in msgs if m.get("sender") == "candidate"]
                last_eval = cand_msgs[-1].get("evaluation", {}) if cand_msgs else {}
                await websocket.send_json({
                    "type": "evaluation",
                    "evaluation": last_eval,
                })
                await websocket.send_json({
                    "type": "interviewer_response",
                    "session": updated,
                    "tts": VoiceService.prepare_tts_payload(last_msg.get("content", "")),
                })
        except asyncio.CancelledError:
            raise
        except Exception as turn_err:
            logger.warning(f"WS turn error: {turn_err}")
            try:
                await websocket.send_json({"type": "error", "detail": str(turn_err)})
            except Exception:
                pass

    try:
        while True:
            payload = await websocket.receive_json()
            msg_type = str(payload.get("type") or "").lower()

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})

            elif msg_type == "interrupt":
                if active_turn_task and not active_turn_task.done():
                    active_turn_task.cancel()
                await websocket.send_json({"type": "status", "status": "listening", "interrupted": True})

            elif msg_type == "repeat_question":
                async with AsyncSessionLocal() as r_db:
                    cur = await InterviewEngine.get_session(db=r_db, session_id=session_id, user_id=user_id)
                msgs = cur.get("messages") or []
                rep_text = next(
                    (m["content"] for m in reversed(msgs) if m.get("sender") == "interviewer"),
                    (cur.get("current_question") or {}).get("prompt", ""),
                )
                await websocket.send_json({
                    "type": "repeat_tts",
                    "tts": VoiceService.prepare_tts_payload(rep_text),
                })

            elif msg_type == "audio_utterance":
                b64 = payload.get("audio_base64") or ""
                mime = str(payload.get("mime_type") or "audio/webm")
                dur = payload.get("duration_seconds")
                fallback_text = str(payload.get("fallback_text") or "").strip()

                await websocket.send_json({"type": "status", "status": "transcribing"})
                transcript_text = fallback_text
                delivery_data: dict[str, Any] | None = None
                engine_used = "browser_fallback"

                if b64:
                    try:
                        raw_bytes = base64.b64decode(b64)
                        ext = ".ogg" if "ogg" in mime else (".m4a" if "mp4" in mime else ".webm")
                        ws_ctx = ""
                        ws_entities: dict[str, Any] = {}
                        try:
                            async with AsyncSessionLocal() as ctx_db:
                                ctx_user = await ctx_db.get(User, user_id)
                                ctx_iv = await ctx_db.get(TechnicalInterview, session_id)
                                if ctx_user and ctx_iv:
                                    ws_ctx, ws_entities = await _build_stt_context_and_entities(ctx_db, ctx_user, ctx_iv)
                        except Exception:
                            ws_ctx = ""
                        stt_res = await asyncio.to_thread(
                            VoiceService.transcribe_audio,
                            raw_bytes,
                            ext,
                            float(dur) if dur else None,
                            ws_ctx,
                            "final",
                            ws_entities,
                        )
                        if stt_res.transcript.strip():
                            if len(fallback_text.split()) > len(stt_res.transcript.split()) + 4:
                                transcript_text = fallback_text
                            else:
                                transcript_text = stt_res.transcript.strip()
                        delivery_data = stt_res.delivery
                        engine_used = stt_res.engine
                    except Exception as stt_err:
                        logger.warning(f"WS STT error: {stt_err}")

                await websocket.send_json({
                    "type": "transcript",
                    "transcript": transcript_text,
                    "engine": engine_used,
                    "delivery": delivery_data or {},
                })

                if transcript_text.strip():
                    await websocket.send_json({"type": "status", "status": "processing"})
                    if not delivery_data:
                        delivery_data = STTClient.analyze_delivery(
                            transcript=transcript_text,
                            duration_seconds=float(dur or max(3.0, len(transcript_text.split()) / 2.2)),
                        )
                    active_turn_task = asyncio.create_task(
                        _run_turn(transcript_text.strip(), "voice", float(dur) if dur else None, delivery_data)
                    )
                else:
                    await websocket.send_json({"type": "status", "status": "waiting"})

            elif msg_type == "text_answer":
                answer = str(payload.get("answer") or "").strip()
                if not answer:
                    continue
                mode = "voice" if payload.get("input_mode") == "voice" else "text"
                dur = payload.get("duration_seconds")
                delivery = payload.get("delivery_metrics")
                if mode == "voice" and not delivery:
                    delivery = STTClient.analyze_delivery(
                        transcript=answer,
                        duration_seconds=float(dur or max(3.0, len(answer.split()) / 2.2)),
                    )
                await websocket.send_json({"type": "status", "status": "processing"})
                active_turn_task = asyncio.create_task(_run_turn(answer, mode, float(dur) if dur else None, delivery))

            elif msg_type == "end_interview":
                async with AsyncSessionLocal() as e_db:
                    done = await InterviewEngine.finish_session(db=e_db, session_id=session_id, user_id=user_id)
                await websocket.send_json({"type": "session_completed", "session": done})
                break

    except WebSocketDisconnect:
        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()
    except Exception as ws_err:
        logger.warning(f"Interview WS closed with error: {ws_err}")
        try:
            await websocket.close(code=1011)
        except Exception:
            pass

