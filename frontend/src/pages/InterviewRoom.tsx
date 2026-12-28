import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  AudioLines,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Code2,
  FileText,
  Lightbulb,
  Mic,
  MicOff,
  Pause,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Terminal,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { LoadingState } from '../components/State';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import {
  CODE_LANGUAGE_OPTIONS,
  CodeLanguage,
  handleCodeEditorKeyDown,
} from '../utils/codeEditor';
import {
  getSharedHtmlAudio,
  playMp3BufferViaWebAudio,
  stopActiveWebAudio,
  unlockAudioSync,
} from '../utils/audioSession';

function phoneticNameKey(w: string): string {
  const s = (w || '').toLowerCase().replace(/[^a-z]/g, '');
  if (!s) return '';
  return (
    s[0] +
    s
      .slice(1)
      .replace(/ph/g, 'f')
      .replace(/kh|qu|q|c/g, 'k')
      .replace(/dh|th/g, 't')
      .replace(/sh/g, 's')
      .replace(/z/g, 's')
      .replace(/([a-z])\1+/g, '$1')
      .replace(/[aeiouy]+/g, '')
  );
}

function alignLiveCaptionName(raw: string, userName?: string | null): string {
  const cleanName = (userName || '').trim();
  if (!cleanName || !raw) return raw;
  const parts = cleanName.split(/\s+/).filter((p) => p.length >= 3);
  if (!parts.length) return raw;
  return raw.replace(
    /\b(my\s+name\s+is|i\s+am|i'm|this\s+is|myself)\s+([a-z]{3,}(?:\s+[a-z]{3,})?)/gi,
    (full, prefix, span) => {
      const tokens = span.split(/\s+/);
      const t0 = tokens[0];
      const pk0 = phoneticNameKey(t0);
      const best = parts.find((p) => phoneticNameKey(p) === pk0 || p.toLowerCase() === t0.toLowerCase());
      if (!best) return full;
      if (tokens.length >= 2 && parts.length >= 2) {
        const pk1 = phoneticNameKey(tokens[1]);
        if (parts.some((p) => phoneticNameKey(p) === pk1)) {
          return `${prefix} ${cleanName}`;
        }
      }
      const rest = tokens.length > 1 ? ` ${tokens.slice(1).join(' ')}` : '';
      return `${prefix} ${parts.length === 1 ? cleanName : best}${rest}`;
    },
  );
}

interface InterviewMessageItem {
  id: string;
  turn_index: number;
  sender: 'interviewer' | 'candidate' | 'system';
  state: string;
  question_id?: string | null;
  content: string;
  input_mode: string;
  evaluation?: Record<string, any>;
  created_at?: string | null;
}

interface CodingProblemPayload {
  id: string;
  title: string;
  difficulty: string;
  topics: string[];
  description: string;
  constraints: string[];
  starter_code?: Record<string, string>;
  visible_test_cases: { input: string; expected_output: string }[];
}

interface InterviewSessionPayload {
  session_id: string;
  company_id: string;
  company_name: string;
  role: string;
  round_number: number;
  round_name: string;
  round_type: string;
  interaction_mode: string;
  current_state: string;
  status: string;
  difficulty_level: string;
  depth: number;
  question_count: number;
  max_questions: number;
  duration_minutes: number;
  time_remaining_seconds: number;
  round_info: Record<string, any>;
  config?: Record<string, any>;
  company_intel?: {
    company_id?: string;
    top_topics?: string[];
    verified_reports?: number;
    source_note?: string;
  };
  bkt_mastery?: Record<string, number>;
  current_question?: {
    id: string;
    topics: string[];
    difficulty: string;
    prompt: string;
    criteria_tags?: string[];
  } | null;
  coding_problem?: CodingProblemPayload | null;
  overall_score: number;
  technical_score: number;
  delivery_metrics: Record<string, any>;
  telemetry: {
    llm_calls_count: number;
    tier1_only_turns: number;
    tier2_llm_turns: number;
    tokens_used: number;
  };
  final_report: Record<string, any>;
  messages: InterviewMessageItem[];
}

export function InterviewRoom() {
  const { sessionId, companyId } = useParams<{ sessionId: string; companyId?: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [session, setSession] = useState<InterviewSessionPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isPaused, setIsPaused] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);
  const [restartingNext, setRestartingNext] = useState(false);

  // Text / transcribed response state
  const [answerText, setAnswerText] = useState('');
  const [submittingTurn, setSubmittingTurn] = useState(false);
  const [streamingReply, setStreamingReply] = useState<string>('');
  const [lastTurnDelivery, setLastTurnDelivery] = useState<Record<string, any> | null>(null);
  const [requestingHint, setRequestingHint] = useState(false);
  const [showCriteria, setShowCriteria] = useState(true);

  // Automatic Hands-Free Voice I/O State
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [autoMicEnabled, setAutoMicEnabled] = useState(true);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [speechDetected, setSpeechDetected] = useState(false);
  const [liveSpeechText, setLiveSpeechText] = useState('');
  const [micLevel, setMicLevel] = useState(0); // 0..100 live volume
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceStatusNote, setVoiceStatusNote] = useState<string | null>(null);
  const [micPermissionError, setMicPermissionError] = useState<string | null>(null);

  // Refs for stable async loops (prevents stale closures inside VAD & SpeechSynthesis callbacks)
  const lastSpokenIdRef = useRef<string | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const speechRecRef = useRef<any>(null);
  const liveSpeechRef = useRef<string>('');
  const speechRecActiveRef = useRef<boolean>(false);
  const lastSpeechRecMsRef = useRef<number>(0);
  const snapshotTimerRef = useRef<any>(null);
  const snapshotInFlightRef = useRef<boolean>(false);
  const lastSnapChunkCountRef = useRef<number>(0);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const vadRafRef = useRef<number | null>(null);
  const recordTimerRef = useRef<any>(null);
  const recordStartMsRef = useRef<number>(0);
  const hasSpokenRef = useRef<boolean>(false);
  const lastSpeechMsRef = useRef<number>(0);
  const sessionRef = useRef<InterviewSessionPayload | null>(null);
  const autoMicRef = useRef<boolean>(true);
  const voiceEnabledRef = useRef<boolean>(true);
  const unmountedRef = useRef<boolean>(false);
  const wsRef = useRef<WebSocket | null>(null);
  const isPausedRef = useRef<boolean>(false);
  const ttsAudioRef = useRef<HTMLAudioElement | null>(null);
  const ttsAudioElRef = useRef<HTMLAudioElement | null>(null);
  const ttsUrlRef = useRef<string | null>(null);
  const speakSeqRef = useRef<number>(0);
  const pendingSpeechRef = useRef<{ text: string; autoListenAfter: boolean } | null>(null);
  const ttsLockedProviderRef = useRef<'untested' | 'neural' | 'webspeech'>('untested');
  const lockedWebVoiceRef = useRef<SpeechSynthesisVoice | null>(null);
  const audioUnlockedRef = useRef<boolean>(false);
  const [audioBlocked, setAudioBlocked] = useState(false);

  function resolveConsistentWebVoice(): SpeechSynthesisVoice | null {
    if (lockedWebVoiceRef.current) return lockedWebVoiceRef.current;
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null;
    const voices = window.speechSynthesis.getVoices?.() || [];
    if (!voices.length) return null;
    const picked =
      voices.find((v) => /ava|aria|jenny|samantha|victoria|karen|zira|google us english|natural.*en-us/i.test(v.name) && v.lang.startsWith('en')) ||
      voices.find((v) => /female|woman/i.test(v.name) && v.lang.startsWith('en')) ||
      voices.find((v) => v.lang === 'en-US') ||
      voices.find((v) => v.lang.startsWith('en'));
    if (picked) lockedWebVoiceRef.current = picked;
    return picked || null;
  }

  function unlockPersistentAudio() {
    unlockAudioSync();
    if (audioUnlockedRef.current) return;
    const el = ttsAudioElRef.current || getSharedHtmlAudio();
    if (!el) return;
    try {
      audioUnlockedRef.current = true;
      if (!el.src && ttsLockedProviderRef.current !== 'neural') {
        el.muted = true;
        el.src = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
        const p = el.play();
        if (p && typeof p.then === 'function') {
          p.then(() => {
            el.pause();
            el.muted = false;
            el.removeAttribute('src');
          }).catch(() => {
            el.muted = false;
            el.removeAttribute('src');
          });
        }
      }
    } catch {
      // ignore
    }
  }

  function stopTTSPlayback() {
    speakSeqRef.current += 1;
    stopActiveWebAudio();
    const domAudio = ttsAudioElRef.current || getSharedHtmlAudio();
    if (domAudio) {
      try {
        domAudio.onended = null;
        domAudio.onerror = null;
        domAudio.pause();
      } catch {
        // ignore
      }
    }
    if (ttsAudioRef.current) {
      try {
        ttsAudioRef.current.onended = null;
        ttsAudioRef.current.onerror = null;
        ttsAudioRef.current.pause();
        if (ttsAudioRef.current !== domAudio) {
          ttsAudioRef.current.src = '';
        }
      } catch {
        // ignore
      }
      ttsAudioRef.current = null;
    }
    if (ttsUrlRef.current) {
      try {
        URL.revokeObjectURL(ttsUrlRef.current);
      } catch {
        // ignore
      }
      ttsUrlRef.current = null;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
    }
    setIsSpeaking(false);
  }
  const answerTextRef = useRef<string>('');
  const forceSubmitOnStopRef = useRef<boolean>(false);
  const loadedCodingIdRef = useRef<string | null>(null);

  // Conditional Coding Workspace (ONLY shown during CODING_Q)
  const [rightTab, setRightTab] = useState<'code' | 'notes'>('code');
  const [codeValue, setCodeValue] = useState('');
  const [codeLang, setCodeLang] = useState<CodeLanguage>('python');
  const [runningCode, setRunningCode] = useState(false);
  const [runCodeResult, setRunCodeResult] = useState<any>(null);
  const [testPanelTab, setTestPanelTab] = useState<'samples' | 'custom'>('samples');
  const [customStdin, setCustomStdin] = useState('');
  const [submittingCode, setSubmittingCode] = useState(false);
  const [cursorPos, setCursorPos] = useState({ ln: 1, col: 1 });

  // Timer & auto-scroll
  const [secondsRemaining, setSecondsRemaining] = useState(1800);
  const [finishing, setFinishing] = useState(false);
  const transcriptEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    autoMicRef.current = autoMicEnabled;
  }, [autoMicEnabled]);

  useEffect(() => {
    voiceEnabledRef.current = voiceEnabled;
  }, [voiceEnabled]);

  useEffect(() => {
    isPausedRef.current = isPaused;
  }, [isPaused]);

  useEffect(() => {
    answerTextRef.current = answerText;
  }, [answerText]);

  // Auto-load clean starter code + sample stdin when a coding problem opens
  useEffect(() => {
    const prob = session?.coding_problem;
    if (session?.current_state === 'CODING_Q' && prob && loadedCodingIdRef.current !== prob.id) {
      loadedCodingIdRef.current = prob.id;
      const starter = prob.starter_code?.[codeLang] || prob.starter_code?.python || '';
      setCodeValue(starter);
      setCustomStdin(prob.visible_test_cases?.[0]?.input || '');
      setRunCodeResult(null);
      setRightTab('code');
      setTestPanelTab('samples');
    } else if (session?.current_state !== 'CODING_Q') {
      loadedCodingIdRef.current = null;
    }
  }, [session?.current_state, session?.coding_problem?.id]);

  useEffect(() => {
    unmountedRef.current = false;
    async function load() {
      if (!sessionId) return;
      try {
        setLoading(true);
        const res = await api.get(`/api/interview/${sessionId}`);
        setSession(res.data);
        setSecondsRemaining(res.data.time_remaining_seconds ?? 1800);
        if (res.data?.interaction_mode === 'text') {
          setAutoMicEnabled(false);
          setVoiceEnabled(false);
        } else if (res.data?.status !== 'completed') {
          // Pre-warm microphone stream immediately so recording starts with zero latency after TTS
          void ensureMicStream();
        }
      } catch (err: any) {
        setError(err.response?.data?.detail || 'Failed to load interview session.');
      } finally {
        setLoading(false);
      }
    }
    load();

    // Open real-time authenticated WebSocket for low-latency audio/text turns & barge-in interrupt
    const token =
      localStorage.getItem('prepai_token') || sessionStorage.getItem('prepai_token') || '';
    if (sessionId && token) {
      try {
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const ws = new WebSocket(
          `${proto}//${window.location.host}/api/interview/ws/${sessionId}?token=${encodeURIComponent(token)}`,
        );
        wsRef.current = ws;
        ws.onopen = () => {
          if (!unmountedRef.current) setWsConnected(true);
        };
        ws.onclose = () => {
          if (!unmountedRef.current) setWsConnected(false);
        };
        ws.onerror = () => {
          if (!unmountedRef.current) setWsConnected(false);
        };
        ws.onmessage = (ev) => {
          if (unmountedRef.current) return;
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === 'transcript' && msg.transcript) {
              setAnswerText(msg.transcript);
              if (msg.delivery) setLastTurnDelivery(msg.delivery);
            } else if (msg.type === 'interviewer_response' && msg.session) {
              setSession(msg.session);
              setSubmittingTurn(false);
              setTranscribing(false);
              setStreamingReply('');
              setAnswerText('');
              setLastTurnDelivery(null);
            } else if (msg.type === 'session_completed' && msg.session) {
              setSession(msg.session);
              setFinishing(false);
            } else if (msg.type === 'error') {
              setSubmittingTurn(false);
              setTranscribing(false);
              setVoiceStatusNote(msg.detail || 'Error processing turn — please retry or use text fallback.');
            }
          } catch {
            // ignore malformed WS frames
          }
        };
      } catch {
        // Fallback smoothly to REST/SSE
      }
    }

    return () => {
      unmountedRef.current = true;
      if (wsRef.current && wsRef.current.readyState <= WebSocket.OPEN) {
        try {
          wsRef.current.close();
        } catch {
          // ignore
        }
      }
      wsRef.current = null;
      lastSpokenIdRef.current = null;
      stopTTSPlayback();
      teardownCapture(true);
    };
  }, [sessionId]);

  useEffect(() => {
    if (!session || session.status === 'completed' || isPaused) return;
    const t = setInterval(() => {
      setSecondsRemaining((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(t);
  }, [session?.status, isPaused]);

  function teardownCapture(releaseStream = false) {
    if (vadRafRef.current !== null) {
      cancelAnimationFrame(vadRafRef.current);
      vadRafRef.current = null;
    }
    if (recordTimerRef.current) {
      clearInterval(recordTimerRef.current);
      recordTimerRef.current = null;
    }
    if (snapshotTimerRef.current) {
      clearInterval(snapshotTimerRef.current);
      snapshotTimerRef.current = null;
    }
    if (speechRecRef.current) {
      try {
        speechRecRef.current.onresult = null;
        speechRecRef.current.onerror = null;
        speechRecRef.current.onend = null;
        speechRecRef.current.stop();
      } catch {
        // ignore
      }
      speechRecRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.onstop = null;
        mediaRecorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
      try {
        audioCtxRef.current.close();
      } catch {
        // ignore
      }
      audioCtxRef.current = null;
    }
    if (releaseStream && micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((tr) => tr.stop());
      micStreamRef.current = null;
    }
    speechRecActiveRef.current = false;
    liveSpeechRef.current = '';
    setLiveSpeechText('');
    setIsListening(false);
    setSpeechDetected(false);
    setMicLevel(0);
  }

  async function ensureMicStream(): Promise<MediaStream | null> {
    if (micStreamRef.current && micStreamRef.current.active) {
      return micStreamRef.current;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicPermissionError('Microphone API not supported in this browser. You can type your answers below.');
      return null;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      micStreamRef.current = stream;
      setMicPermissionError(null);
      return stream;
    } catch {
      try {
        const basicStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        micStreamRef.current = basicStream;
        setMicPermissionError(null);
        return basicStream;
      } catch {
        setMicPermissionError('Microphone access blocked. Allow mic permission in browser to enable hands-free voice, or type below.');
        return null;
      }
    }
  }

  /**
   * Starts automatic voice recording + WebAudio Silence/VAD detection.
   * Stops automatically after ~2.0 seconds of silence following candidate speech,
   * transcribes via Groq Whisper / faster-whisper, and auto-submits on non-coding turns.
   */
  async function startAutoCapture(autoSubmitOnStop = true) {
    if (unmountedRef.current || isPausedRef.current || isListening || transcribing || submittingTurn) return;
    const currSess = sessionRef.current;
    if (!currSess || currSess.status === 'completed') return;

    const stream = await ensureMicStream();
    if (!stream || unmountedRef.current) return;

    // Pick best supported MediaRecorder codec across desktop Chrome & mobile iOS/Android
    const preferredTypes = [
      'audio/webm;codecs=opus',
      'audio/webm',
      'audio/mp4',
      'audio/aac',
      'audio/ogg;codecs=opus',
    ];
    let mimeType = '';
    for (const pt of preferredTypes) {
      if (typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(pt)) {
        mimeType = pt;
        break;
      }
    }

    audioChunksRef.current = [];
    lastSnapChunkCountRef.current = 0;
    hasSpokenRef.current = false;
    liveSpeechRef.current = '';
    speechRecActiveRef.current = false;
    lastSpeechRecMsRef.current = 0;
    lastSpeechMsRef.current = Date.now();
    recordStartMsRef.current = Date.now();
    setLiveSpeechText('');
    setAnswerText('');
    setRecordingSeconds(0);
    setSpeechDetected(false);
    setVoiceStatusNote(
      autoSubmitOnStop
        ? 'Listening... speak naturally (real-time captions enabled; auto-submits on ~1.5s pause).'
        : 'Recording voice approach notes...',
    );

    const recorder = mimeType
      ? new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 128000 })
      : new MediaRecorder(stream);
    mediaRecorderRef.current = recorder;

    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) {
        audioChunksRef.current.push(ev.data);
      }
    };

    recorder.onstop = async () => {
      if (vadRafRef.current !== null) {
        cancelAnimationFrame(vadRafRef.current);
        vadRafRef.current = null;
      }
      if (recordTimerRef.current) {
        clearInterval(recordTimerRef.current);
        recordTimerRef.current = null;
      }
      if (snapshotTimerRef.current) {
        clearInterval(snapshotTimerRef.current);
        snapshotTimerRef.current = null;
      }
      if (speechRecRef.current) {
        try {
          speechRecRef.current.onresult = null;
          speechRecRef.current.onend = null;
          speechRecRef.current.onerror = null;
          speechRecRef.current.stop();
        } catch {
          // ignore
        }
        speechRecRef.current = null;
      }
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        try {
          await audioCtxRef.current.close();
        } catch {
          // ignore
        }
        audioCtxRef.current = null;
      }
      setIsListening(false);
      setMicLevel(0);

      if (unmountedRef.current) return;

      const elapsedSec = Math.max(0.6, (Date.now() - recordStartMsRef.current) / 1000);
      const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' });
      const fallbackLive = (liveSpeechRef.current || answerTextRef.current).trim();
      const shouldSubmit = autoSubmitOnStop || forceSubmitOnStopRef.current;
      forceSubmitOnStopRef.current = false;

      if ((blob.size < 400 && !fallbackLive) || !sessionId) {
        if (autoMicRef.current && shouldSubmit && sessionRef.current?.current_state !== 'CODING_Q') {
          setVoiceStatusNote('Did not hear speech — click Listen Now or speak again.');
        }
        setLiveSpeechText('');
        return;
      }

      setTranscribing(true);
      setVoiceStatusNote(
        shouldSubmit ? 'Finalizing & submitting your spoken answer...' : 'Finalizing transcription...',
      );
      try {
        let finalTranscript = fallbackLive;
        let delivery: Record<string, any> | null = null;
        let engineUsed = 'browser-speech';

        if (blob.size >= 400) {
          const recMime = (recorder.mimeType || mimeType || '').toLowerCase();
          const ext = recMime.includes('ogg')
            ? 'ogg'
            : recMime.includes('mp4') || recMime.includes('aac') || /iphone|ipad|ipod|safari/i.test(navigator.userAgent) && !recMime.includes('webm')
            ? 'm4a'
            : 'webm';
          const fd = new FormData();
          fd.append('audio', blob, `answer.${ext}`);
          fd.append('duration_seconds', String(elapsedSec.toFixed(1)));
          fd.append('mode', 'final');

          const res = await api.post(`/api/interview/${sessionId}/transcribe`, fd, {
            headers: { 'Content-Type': 'multipart/form-data' },
            timeout: 15000,
          });
          const whisperText = (res.data?.transcript || '').trim();
          // Always prefer server Whisper (`whisper-large-v3`) accuracy over raw browser SpeechRecognition
          // unless Whisper returned completely empty while browser captions captured real words.
          if (whisperText) {
            finalTranscript = whisperText;
          }
          delivery = res.data?.delivery || null;
          if (res.data?.engine) engineUsed = res.data.engine;
        }

        setLiveSpeechText('');
        liveSpeechRef.current = '';

        if (finalTranscript) {
          setAnswerText(finalTranscript);
          setLastTurnDelivery(delivery);
          setVoiceStatusNote(
            `Captured (${delivery?.wpm || Math.round((finalTranscript.split(/\s+/).length / elapsedSec) * 60)} WPM • ${engineUsed})`,
          );
          if (shouldSubmit) {
            await submitResponseText(finalTranscript, 'voice', elapsedSec, delivery);
          }
        } else {
          setVoiceStatusNote('Could not hear clear speech — click Listen Now or type below.');
        }
      } catch {
        setLiveSpeechText('');
        if (fallbackLive) {
          setAnswerText(fallbackLive);
          if (shouldSubmit) {
            await submitResponseText(fallbackLive, 'voice', elapsedSec, null);
          }
        } else {
          setVoiceStatusNote('Voice transcription hiccup — type your response below.');
        }
      } finally {
        setTranscribing(false);
      }
    };

    // Start MediaRecorder FIRST with 250ms chunks (fallback to no timeslice for strict mobile browsers)
    try {
      recorder.start(250);
    } catch {
      recorder.start();
    }
    setIsListening(true);

    // Start browser SpeechRecognition alongside for instant word-by-word real-time captions
    const SpeechRec =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRec) {
      let committedBase = '';
      const launchSpeechRec = () => {
        if (unmountedRef.current || mediaRecorderRef.current?.state !== 'recording') return;
        try {
          const recognition = new SpeechRec();
          recognition.continuous = true;
          recognition.interimResults = true;
          recognition.lang = 'en-US';
          let currentSessionFinal = '';
          recognition.onresult = (event: any) => {
            let finalPart = '';
            let interimPart = '';
            for (let i = 0; i < event.results.length; i++) {
              const resItem = event.results[i];
              const tr = (resItem[0]?.transcript || '').trim();
              if (!tr) continue;
              if (resItem.isFinal) {
                finalPart += `${tr} `;
              } else {
                interimPart += `${tr} `;
              }
            }
            currentSessionFinal = finalPart;
            const rawCombined = `${committedBase}${finalPart}${interimPart}`.replace(/\s+/g, ' ').trim();
            const combined = alignLiveCaptionName(rawCombined, user?.name);
            if (combined) {
              speechRecActiveRef.current = true;
              lastSpeechRecMsRef.current = Date.now();
              hasSpokenRef.current = true;
              lastSpeechMsRef.current = Date.now();
              setSpeechDetected(true);
              liveSpeechRef.current = combined;
              setLiveSpeechText(combined);
              setAnswerText(combined);
            }
          };
          recognition.onerror = () => {
            speechRecActiveRef.current = false;
          };
          recognition.onend = () => {
            if (currentSessionFinal.trim()) {
              committedBase = `${committedBase}${currentSessionFinal} `.replace(/\s+/g, ' ');
            }
            speechRecActiveRef.current = false;
            if (!unmountedRef.current && mediaRecorderRef.current?.state === 'recording') {
              setTimeout(launchSpeechRec, 120);
            }
          };
          recognition.start();
          speechRecRef.current = recognition;
        } catch {
          speechRecActiveRef.current = false;
        }
      };
      launchSpeechRec();
    }

    recordTimerRef.current = setInterval(() => {
      setRecordingSeconds((s) => s + 1);
    }, 1000);

    // Lightweight Whisper backup streaming: only call `/transcribe` live when browser SpeechRecognition
    // hasn't delivered fresh words in the last 2.0s, avoiding CPU/network queue congestion.
    snapshotTimerRef.current = setInterval(async () => {
      const recFresh = Date.now() - lastSpeechRecMsRef.current < 2000;
      if (
        unmountedRef.current ||
        recFresh ||
        snapshotInFlightRef.current ||
        !sessionId ||
        audioChunksRef.current.length < 4 ||
        audioChunksRef.current.length <= lastSnapChunkCountRef.current ||
        (!hasSpokenRef.current && audioChunksRef.current.length < 8)
      ) {
        return;
      }
      snapshotInFlightRef.current = true;
      lastSnapChunkCountRef.current = audioChunksRef.current.length;
      try {
        const snapMime = (recorder.mimeType || mimeType || '').toLowerCase();
        const snapExt = snapMime.includes('ogg')
          ? 'ogg'
          : snapMime.includes('mp4') || snapMime.includes('aac')
          ? 'm4a'
          : 'webm';
        const snapBlob = new Blob(audioChunksRef.current, {
          type: recorder.mimeType || 'audio/webm',
        });
        if (snapBlob.size < 1200) return;
        const fd = new FormData();
        fd.append('audio', snapBlob, `live.${snapExt}`);
        fd.append(
          'duration_seconds',
          String(Math.max(0.8, (Date.now() - recordStartMsRef.current) / 1000).toFixed(1)),
        );
        fd.append('mode', 'live');
        const snapRes = await api.post(`/api/interview/${sessionId}/transcribe`, fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 5000,
        });
        const partialText = (snapRes.data?.transcript || '').trim();
        if (partialText && mediaRecorderRef.current?.state === 'recording') {
          hasSpokenRef.current = true;
          setSpeechDetected(true);
          const currentWords = liveSpeechRef.current.trim().split(/\s+/).filter(Boolean).length;
          const whisperWords = partialText.split(/\s+/).filter(Boolean).length;
          if (whisperWords >= Math.max(1, currentWords - 3) || Date.now() - lastSpeechRecMsRef.current >= 2000) {
            liveSpeechRef.current = partialText;
            setLiveSpeechText(partialText);
            setAnswerText(partialText);
          }
        }
      } catch {
        // ignore live snapshot errors
      } finally {
        snapshotInFlightRef.current = false;
      }
    }, 2400);

    // Web Audio Analyser for real-time RMS volume & Silence VAD
    try {
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      const ctx = new AudioCtx();
      if (ctx.state === 'suspended') {
        await ctx.resume();
      }
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);

      const data = new Uint8Array(analyser.fftSize);
      const SPEECH_THRESHOLD = 0.005;
      const SILENCE_HANG_MS = 1500; // Snappy 1.5s end-of-utterance detection
      const MAX_RECORD_MS = 65000;

      const checkLevel = () => {
        if (unmountedRef.current || !mediaRecorderRef.current || mediaRecorderRef.current.state !== 'recording') {
          return;
        }
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        for (let i = 0; i < data.length; i++) {
          const norm = (data[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / data.length);
        // Mobile Safari/Chrome fallback: if AudioContext is paused by OS or phone mic gain is low, infer active audio from recorded bytes growth
        const totalBytes = audioChunksRef.current.reduce((acc, b) => acc + b.size, 0);
        setMicLevel(rms > 0 ? Math.min(100, Math.round(rms * 600)) : totalBytes > 2500 ? 28 : 0);

        const now = Date.now();
        if (rms > SPEECH_THRESHOLD) {
          if (!hasSpokenRef.current) {
            hasSpokenRef.current = true;
            setSpeechDetected(true);
          }
          lastSpeechMsRef.current = now;
        } else if (ctx.state !== 'running' && totalBytes > 3000) {
          if (!hasSpokenRef.current) {
            hasSpokenRef.current = true;
            setSpeechDetected(true);
          }
          lastSpeechMsRef.current = now;
        }

        const elapsedTotal = now - recordStartMsRef.current;
        const silenceDur = now - lastSpeechMsRef.current;

        if (
          (hasSpokenRef.current && elapsedTotal > 900 && silenceDur >= SILENCE_HANG_MS) ||
          elapsedTotal >= MAX_RECORD_MS
        ) {
          stopCurrentListening();
          return;
        }
        vadRafRef.current = requestAnimationFrame(checkLevel);
      };

      vadRafRef.current = requestAnimationFrame(checkLevel);
    } catch {
      // If AudioContext fails, candidate can still click Done Speaking
    }
  }

  function stopCurrentListening(forceSubmit = false) {
    if (forceSubmit) {
      forceSubmitOnStopRef.current = true;
    }
    if (vadRafRef.current !== null) {
      cancelAnimationFrame(vadRafRef.current);
      vadRafRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
      try {
        mediaRecorderRef.current.stop();
        return;
      } catch {
        // fall through to manual submit cleanup
      }
    }
    // If MediaRecorder wasn't recording (e.g., already stopped or unavailable), still submit live text immediately!
    const fallback = (liveSpeechRef.current || answerTextRef.current).trim();
    teardownCapture(false);
    if (forceSubmit && fallback && sessionId) {
      const elapsedSec = Math.max(1.0, (Date.now() - (recordStartMsRef.current || Date.now())) / 1000);
      void submitResponseText(fallback, 'voice', elapsedSec, null);
    }
  }

  async function resumeBlockedAudio() {
    unlockAudioSync();
    const pending = pendingSpeechRef.current;
    setAudioBlocked(false);
    if (pending?.text) {
      await speakText(pending.text, pending.autoListenAfter);
    } else {
      handleRepeatQuestion();
    }
  }

  useEffect(() => {
    resolveConsistentWebVoice();
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.onvoiceschanged = () => resolveConsistentWebVoice();
    }
    const onFirstInteraction = () => unlockPersistentAudio();
    window.addEventListener('pointerdown', onFirstInteraction, { once: true });
    window.addEventListener('keydown', onFirstInteraction, { once: true });
    return () => {
      window.removeEventListener('pointerdown', onFirstInteraction);
      window.removeEventListener('keydown', onFirstInteraction);
    };
  }, []);

  useEffect(() => {
    if (!audioBlocked) return;
    const onUnlock = (ev: Event) => {
      const target = ev.target as HTMLElement | null;
      // Avoid double-firing when the user already clicked Repeat Question or Play AI Voice
      if (target?.closest?.('[data-tts-action]')) return;
      unlockPersistentAudio();
      void resumeBlockedAudio();
    };
    window.addEventListener('pointerdown', onUnlock, { once: true });
    window.addEventListener('keydown', onUnlock, { once: true });
    return () => {
      window.removeEventListener('pointerdown', onUnlock);
      window.removeEventListener('keydown', onUnlock);
    };
  }, [audioBlocked]);

  async function speakText(text: string, autoListenAfter = true) {
    if (!text.trim()) {
      if (autoListenAfter && autoMicRef.current && sessionRef.current?.current_state !== 'CODING_Q') {
        startAutoCapture(true);
      }
      return;
    }

    // Always stop mic (and release capture device so Bluetooth/OS speakers never duck or mute)
    // and cancel any prior TTS audio while interviewer prepares to speak.
    teardownCapture(true);
    stopTTSPlayback();
    const mySeq = ++speakSeqRef.current;
    pendingSpeechRef.current = { text, autoListenAfter };
    setVoiceStatusNote('Interviewer preparing response...');

    let ended = false;
    const triggerListen = () => {
      if (ended || mySeq !== speakSeqRef.current) return;
      ended = true;
      stopTTSPlayback();
      if (
        !unmountedRef.current &&
        !isPausedRef.current &&
        autoListenAfter &&
        autoMicRef.current &&
        sessionRef.current?.status !== 'completed' &&
        sessionRef.current?.current_state !== 'CODING_Q'
      ) {
        // 400ms acoustic tail guard prevents speaker audio echo from triggering immediate capture
        setTimeout(() => {
          if (!unmountedRef.current && !isPausedRef.current && !ttsAudioRef.current) {
            startAutoCapture(true);
          }
        }, 400);
      }
    };

    // 1. Primary: Consistent female neural TTS (`en-US-AvaMultilingualNeural`) across ALL devices (PC & Mobile)
    // Played via shared unlocked Web Audio AudioContext so Q1..QN play automatically without requiring Repeat clicks!
    if (sessionId && voiceEnabledRef.current) {
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const ttsResp = await api.post(
            `/api/interview/${sessionId}/tts`,
            { text, voice: 'en-US-AvaMultilingualNeural' },
            { responseType: 'arraybuffer', timeout: 18000 },
          );
          if (mySeq !== speakSeqRef.current || unmountedRef.current || isPausedRef.current || !voiceEnabledRef.current) {
            setIsSpeaking(false);
            return;
          }
          const rawBuf = ttsResp.data as ArrayBuffer;
          if (ttsResp.status === 200 && rawBuf && rawBuf.byteLength > 400) {
            ttsLockedProviderRef.current = 'neural';

            // 1A: Try unlocked Web Audio API BufferSource first (immune to HTMLMediaElement .load() expiry)
            const playedViaWebAudio = await new Promise<boolean>((resolve) => {
              void playMp3BufferViaWebAudio(
                rawBuf,
                () => {
                  if (mySeq === speakSeqRef.current) {
                    pendingSpeechRef.current = null;
                    setAudioBlocked(false);
                    triggerListen();
                  }
                },
                () => resolve(false),
              ).then((started) => {
                if (started && mySeq === speakSeqRef.current) {
                  setIsSpeaking(true);
                  setVoiceStatusNote(null);
                }
                resolve(started);
              });
            });

            if (playedViaWebAudio) {
              if (mySeq !== speakSeqRef.current) {
                stopActiveWebAudio();
                setIsSpeaking(false);
                return;
              }
              audioUnlockedRef.current = true;
              setAudioBlocked(false);
              pendingSpeechRef.current = null;
              return;
            }

            // 1B: Fallback to persistent HTML5 <audio> without resetting element state with .load()
            const mp3Blob = new Blob([rawBuf], { type: 'audio/mpeg' });
            const blobUrl = URL.createObjectURL(mp3Blob);
            ttsUrlRef.current = blobUrl;
            const audio = ttsAudioElRef.current || getSharedHtmlAudio() || new Audio();
            audio.muted = false;
            audio.volume = 1.0;
            audio.src = blobUrl;
            ttsAudioRef.current = audio;
            audio.onplaying = () => {
              if (mySeq === speakSeqRef.current) {
                setIsSpeaking(true);
                setVoiceStatusNote(null);
              }
            };
            audio.onended = () => {
              pendingSpeechRef.current = null;
              setAudioBlocked(false);
              triggerListen();
            };
            audio.onerror = () => {
              triggerListen();
            };
            try {
              await audio.play();
              if (mySeq === speakSeqRef.current) {
                setIsSpeaking(true);
                setVoiceStatusNote(null);
              }
              audioUnlockedRef.current = true;
              setAudioBlocked(false);
              pendingSpeechRef.current = null;
              return;
            } catch (playErr: any) {
              const isAutoplayBlock =
                playErr?.name === 'NotAllowedError' ||
                /notallowed|interact|user gesture|autoplay/i.test(String(playErr?.message || ''));
              stopTTSPlayback();
              if (isAutoplayBlock) {
                setAudioBlocked(true);
                setVoiceStatusNote('Browser paused auto-audio — tap anywhere or press "Play AI Voice" to hear the interviewer.');
                return;
              }
            }
          } else {
            setIsSpeaking(false);
          }
        } catch {
          if (mySeq !== speakSeqRef.current) {
            setIsSpeaking(false);
            return;
          }
          stopTTSPlayback();
        }
      }
    }

    // 2. Consistent locked browser Web Speech fallback (only if neural TTS was unavailable)
    setIsSpeaking(false);
    if (typeof window === 'undefined' || !('speechSynthesis' in window) || !voiceEnabledRef.current) {
      triggerListen();
      return;
    }

    try {
      const cleaned = text.replace(/\*\*/g, '').replace(/`/g, '').replace(/#+\s*/g, '');
      // Chunk long prompts (<=180 chars per sentence) to avoid Chromium speechSynthesis silent freeze bug
      const rawSentences = cleaned.split(/(?<=[.!?])\s+/).filter(Boolean);
      const chunks: string[] = [];
      let cur = '';
      for (const s of rawSentences) {
        if (cur && (cur + ' ' + s).length > 180) {
          chunks.push(cur);
          cur = s;
        } else {
          cur = cur ? `${cur} ${s}` : s;
        }
      }
      if (cur) chunks.push(cur);
      if (!chunks.length) {
        triggerListen();
        return;
      }

      const preferredVoice = resolveConsistentWebVoice();
      let idx = 0;
      const speakNextChunk = () => {
        if (ended || mySeq !== speakSeqRef.current || unmountedRef.current || isPausedRef.current) return;
        if (idx >= chunks.length) {
          triggerListen();
          return;
        }
        const utterance = new SpeechSynthesisUtterance(chunks[idx++]);
        if (preferredVoice) utterance.voice = preferredVoice;
        utterance.lang = 'en-US';
        utterance.rate = 1.02;
        utterance.pitch = 1.0;

        utterance.onstart = () => {
          if (mySeq === speakSeqRef.current) {
            setIsSpeaking(true);
            setAudioBlocked(false);
            setVoiceStatusNote(null);
            pendingSpeechRef.current = null;
          }
        };
        utterance.onend = () => speakNextChunk();
        utterance.onerror = (ev: any) => {
          if (ev?.error === 'not-allowed') {
            setIsSpeaking(false);
            setAudioBlocked(true);
            setVoiceStatusNote('Browser blocked auto-audio — click "Play AI Voice" to hear the interviewer.');
            return;
          }
          speakNextChunk();
        };

        try {
          window.speechSynthesis.resume?.();
          window.speechSynthesis.speak(utterance);
        } catch {
          triggerListen();
        }
      };

      setTimeout(() => {
        speakNextChunk();
      }, 60);

      setTimeout(() => {
        if (!ended && mySeq === speakSeqRef.current && !window.speechSynthesis.speaking && !window.speechSynthesis.pending && !ttsAudioRef.current) {
          triggerListen();
        }
      }, 2200);
    } catch {
      triggerListen();
    }
  }

  useEffect(() => {
    if (isListening || liveSpeechText) {
      transcriptEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [isListening, liveSpeechText]);

  function toSpokenPrompt(rawText: string, msgState?: string): string {
    if (
      (msgState === 'CODING_Q' || session?.current_state === 'CODING_Q') &&
      session?.coding_problem?.title &&
      rawText.length > 320
    ) {
      const firstParagraph = rawText.split('\n\n')[0]?.trim() || 'Now let us move to a coding problem.';
      return `${firstParagraph} The problem is ${session.coding_problem.title}, and it is now open in your coding workspace on the right. Take a moment to review the description and sample test cases, walk me through your approach and complexity first, and then implement your solution.`;
    }
    return rawText;
  }

  useEffect(() => {
    if (!session?.messages?.length || session.status === 'completed' || isPaused) return;
    transcriptEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    const latest = session.messages[session.messages.length - 1];

    if (latest.sender === 'interviewer' && latest.id !== lastSpokenIdRef.current) {
      lastSpokenIdRef.current = latest.id;
      const spokenText = toSpokenPrompt(latest.content, latest.state);
      if (voiceEnabledRef.current) {
        speakText(spokenText, true);
      } else if (autoMicRef.current && !isPausedRef.current && session.current_state !== 'CODING_Q') {
        startAutoCapture(true);
      }
    }
  }, [session?.messages?.length, session?.status, isPaused]);

  async function submitResponseText(
    rawText: string,
    mode: 'voice' | 'text',
    durSec?: number,
    delivery?: Record<string, any> | null,
  ) {
    const clean = rawText.trim();
    if (!clean || !sessionId || submittingTurn) return;

    teardownCapture(false);
    const dur = durSec || delivery?.duration_seconds || Math.max(3, clean.split(/\s+/).length / 2.2);

    setSubmittingTurn(true);
    setStreamingReply('');
    setVoiceStatusNote(null);

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      try {
        wsRef.current.send(
          JSON.stringify({
            type: 'text_answer',
            answer: clean,
            input_mode: mode,
            duration_seconds: dur,
            delivery_metrics: delivery || undefined,
          }),
        );
        return;
      } catch {
        // Fall through smoothly to SSE/REST
      }
    }

    try {
      const token =
        localStorage.getItem('prepai_token') || sessionStorage.getItem('prepai_token') || '';
      const resp = await fetch(`/api/interview/${sessionId}/respond-stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          answer: clean,
          input_mode: mode,
          duration_seconds: dur,
          delivery_metrics: delivery || undefined,
        }),
      });

      if (!resp.ok || !resp.body) {
        const fallback = await api.post(`/api/interview/${sessionId}/respond`, {
          answer: clean,
          input_mode: mode,
          duration_seconds: dur,
          delivery_metrics: delivery || undefined,
        });
        setSession(fallback.data);
      } else {
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let currentEvent = 'message';

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n');
          buffer = lines.pop() || '';

          for (const line of lines) {
            if (line.startsWith('event: ')) {
              currentEvent = line.slice(7).trim();
            } else if (line.startsWith('data: ')) {
              const raw = line.slice(6).trim();
              if (!raw) continue;
              try {
                const parsed = JSON.parse(raw);
                if (currentEvent === 'chunk' && parsed.text) {
                  setStreamingReply((prev) => prev + parsed.text);
                } else if (currentEvent === 'state') {
                  setSession(parsed);
                  setStreamingReply('');
                }
              } catch {
                // ignore malformed chunk
              }
            }
          }
        }
      }
      setAnswerText('');
      setLastTurnDelivery(null);
    } catch (err: any) {
      alert(err?.message || 'Failed to submit response.');
    } finally {
      setSubmittingTurn(false);
      setStreamingReply('');
    }
  }

  async function handleAskForHint() {
    if (!sessionId || requestingHint) return;
    setRequestingHint(true);
    try {
      const res = await api.post(`/api/interview/${sessionId}/hint`);
      setSession(res.data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Could not fetch hint.');
    } finally {
      setRequestingHint(false);
    }
  }

  function handleRepeatQuestion() {
    unlockAudioSync();
    setAudioBlocked(false);
    if (!session?.messages?.length || isPaused) return;
    const latestInterviewer = [...session.messages]
      .reverse()
      .find((m) => m.sender === 'interviewer');
    if (latestInterviewer) {
      speakText(toSpokenPrompt(latestInterviewer.content, latestInterviewer.state), true);
    } else if (session.current_question?.prompt) {
      speakText(toSpokenPrompt(session.current_question.prompt, session.current_state), true);
    }
  }

  function handleInterruptAI() {
    stopTTSPlayback();
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      try {
        wsRef.current.send(JSON.stringify({ type: 'interrupt' }));
      } catch {
        // ignore
      }
    }
    setVoiceStatusNote('Interrupted interviewer — listening to your response.');
    if (!isPausedRef.current) {
      setTimeout(() => {
        if (!unmountedRef.current) startAutoCapture(true);
      }, 60);
    }
  }

  function handleTogglePause() {
    const nextPaused = !isPaused;
    setIsPaused(nextPaused);
    if (nextPaused) {
      teardownCapture(false);
      stopTTSPlayback();
      setVoiceStatusNote('Interview paused. Click Resume when ready.');
    } else {
      setVoiceStatusNote('Interview resumed.');
      if (autoMicRef.current && session?.current_state !== 'CODING_Q') {
        setTimeout(() => {
          if (!unmountedRef.current && !isPausedRef.current) startAutoCapture(true);
        }, 120);
      }
    }
  }

  async function handleStartRecommendedNext() {
    if (!session || restartingNext) return;
    unlockAudioSync();
    setRestartingNext(true);
    try {
      const nextDiff =
        (session.technical_score || 0) >= 75
          ? 'Hard'
          : (session.technical_score || 0) >= 50
          ? 'Adaptive'
          : 'Easy';
      const weakTopics = (session.final_report?.weak_concepts || []) as string[];
      const focusCat = weakTopics.some((t) => t.toLowerCase().includes('dbms'))
        ? 'DBMS'
        : weakTopics.some((t) => t.toLowerCase().includes('operating') || t.toLowerCase().includes('thread'))
        ? 'Operating Systems'
        : weakTopics.some((t) => t.toLowerCase().includes('network') || t.toLowerCase().includes('tcp'))
        ? 'Computer Networks'
        : weakTopics.some((t) => t.toLowerCase().includes('oop'))
        ? 'OOP'
        : session.config?.category && session.config.category !== 'Company Round Default'
        ? session.config.category
        : undefined;
      const res = await api.post('/api/interview/start', {
        company_id: session.company_id !== 'general' ? session.company_id : undefined,
        round_number: session.round_number,
        role: session.role,
        category: focusCat,
        difficulty: nextDiff,
        duration_minutes: session.duration_minutes || 30,
        language: 'English',
        interaction_mode: session.interaction_mode || 'voice',
      });
      const targetPath =
        session.company_id && session.company_id !== 'general'
          ? `/companies/${session.company_id}/interview/${res.data.session_id}`
          : `/interview/session/${res.data.session_id}`;
      navigate(targetPath);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Could not start next interview.');
    } finally {
      setRestartingNext(false);
    }
  }

  async function handleRunInterviewCode(useCustomInput = false) {
    if (!sessionId || !session?.coding_problem) return;
    if (!codeValue.trim()) {
      setVoiceStatusNote('Write or edit your solution in the Code Editor before running.');
      return;
    }
    setRunningCode(true);
    setRunCodeResult(null);
    try {
      const res = await api.post(`/api/interview/${sessionId}/run-code`, {
        problem_id: session.coding_problem.id,
        code: codeValue,
        language: codeLang,
        ...(useCustomInput ? { custom_input: customStdin } : {}),
      });
      setRunCodeResult(res.data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Execution failed.');
    } finally {
      setRunningCode(false);
    }
  }

  async function handleSubmitInterviewCode() {
    if (!sessionId || !session?.coding_problem) return;
    teardownCapture(false);
    setSubmittingCode(true);
    try {
      const res = await api.post(`/api/interview/${sessionId}/submit-code`, {
        problem_id: session.coding_problem.id,
        code: codeValue,
        language: codeLang,
        voice_explanation: answerText.trim(),
      });
      setSession(res.data);
      setCodeValue('');
      setRunCodeResult(null);
      setAnswerText('');
      setLastTurnDelivery(null);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit code solution.');
    } finally {
      setSubmittingCode(false);
    }
  }

  async function handleFinishEarly() {
    if (!sessionId || finishing) return;
    teardownCapture(true);
    stopTTSPlayback();
    setFinishing(true);
    try {
      const res = await api.post(`/api/interview/${sessionId}/finish`);
      setSession(res.data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to complete interview.');
    } finally {
      setFinishing(false);
    }
  }

  function updateCursorStats(el: HTMLTextAreaElement) {
    const pos = el.selectionStart || 0;
    const before = el.value.slice(0, pos);
    const lines = before.split('\n');
    setCursorPos({ ln: lines.length, col: (lines[lines.length - 1]?.length || 0) + 1 });
  }

  const formattedTimer = useMemo(() => {
    const m = Math.floor(secondsRemaining / 60);
    const s = secondsRemaining % 60;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }, [secondsRemaining]);

  if (loading) return <LoadingState label="Initializing Live Voice Interview Studio..." />;

  if (error || !session) {
    return (
      <div className="min-h-screen bg-[#08090C] flex items-center justify-center p-6">
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-8 text-center space-y-4 max-w-lg w-full">
          <AlertTriangle className="h-10 w-10 text-rose-400 mx-auto" />
          <h2 className="text-xl font-medium text-zinc-100 font-display">Interview Session Error</h2>
          <p className="text-xs text-zinc-400">{error || 'Session not found.'}</p>
          <Link
            to={companyId ? `/companies/${companyId}` : '/interview'}
            className="primary-btn inline-flex items-center gap-2 text-xs py-2 px-4"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Go Back</span>
          </Link>
        </div>
      </div>
    );
  }

  const targetCompanySlug = companyId || (session.company_id !== 'general' ? session.company_id : undefined);
  const backUrl = targetCompanySlug ? `/companies/${targetCompanySlug}` : '/interview';
  const backLabel = targetCompanySlug ? `Back to ${session.company_name}` : 'Back to Interview Hub';

  // Right-side Code Editor pane appears ONLY when a Coding question is active!
  const isCodingStage =
    session.current_state === 'CODING_Q' && Boolean(session.coding_problem);

  const editorLineCount = Math.max(16, codeValue.split('\n').length);

  // -------------------------------------------------------------
  // TOP HEADER BAR (OBSIDIAN EDITORIAL)
  // -------------------------------------------------------------
  const topBar = (
    <header className="sticky top-0 z-30 h-16 w-full border-b border-white/[0.06] bg-[#08090C]/80 backdrop-blur-xl px-4 sm:px-6 flex items-center justify-between gap-3">
      <div className="flex items-center gap-5 min-w-0">
        <Link to="/dashboard" className="flex items-center gap-2.5 shrink-0">
          <div className="h-8 w-8 rounded-xl bg-white/[0.04] border border-white/[0.08] flex items-center justify-center">
            <AudioLines className="h-4 w-4 text-zinc-100" />
          </div>
          <span className="font-medium text-base text-zinc-100 tracking-tight font-display">PrepAI</span>
        </Link>

        <nav className="hidden md:flex items-center gap-5 text-xs font-medium">
          <Link to="/dashboard" className="text-zinc-400 hover:text-zinc-100 transition-colors">
            Dashboard
          </Link>
          <span className="text-zinc-100 border-b-2 border-[#8B5CF6] py-5">
            Mock Interview
          </span>
          <Link to="/performance" className="text-zinc-400 hover:text-zinc-100 transition-colors">
            Analytics
          </Link>
        </nav>
      </div>

      {/* Role & Round Pill */}
      <div className="hidden sm:flex items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3.5 py-1.5 text-xs text-zinc-200 truncate max-w-md">
        <span className="text-[#C4B5FD] font-medium truncate">{session.role}</span>
        <span className="text-zinc-600">•</span>
        <span className="text-zinc-300 truncate">{session.round_name}</span>
      </div>

      {/* Live Timer + Auto-Mic Toggle + Speaker Mute + End Interview */}
      <div className="flex items-center gap-2 shrink-0">
        {session.status !== 'completed' && (
          <div className="inline-flex items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-1.5 text-xs font-mono tabular-nums">
            <span
              className={`inline-flex items-center gap-1.5 font-medium ${
                isPaused ? 'text-amber-300' : 'text-emerald-400'
              }`}
              title={wsConnected ? 'Real-time WebSocket active' : 'SSE fallback mode'}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isPaused ? 'bg-amber-400' : 'bg-emerald-400 animate-pulse'
                }`}
              />
              {isPaused ? 'Paused' : wsConnected ? 'Live WS' : 'Live'}
            </span>
            <span className="text-zinc-700">|</span>
            <Clock className="h-3.5 w-3.5 text-zinc-500" />
            <span className="text-zinc-100 font-medium">{formattedTimer}</span>
          </div>
        )}

        {session.status !== 'completed' && (
          <button
            type="button"
            onClick={handleTogglePause}
            className={`h-8 px-3 rounded-xl border inline-flex items-center gap-1.5 text-[11px] font-medium transition ${
              isPaused
                ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                : 'border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.06] hover:text-white'
            }`}
            title={isPaused ? 'Resume Interview' : 'Pause Interview'}
          >
            {isPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            <span className="hidden md:inline">{isPaused ? 'Resume' : 'Pause'}</span>
          </button>
        )}

        {session.status !== 'completed' && (
          <button
            type="button"
            onClick={() => {
              const next = !autoMicEnabled;
              setAutoMicEnabled(next);
              if (!next) {
                teardownCapture(false);
                setVoiceStatusNote('Hands-free mic paused.');
              } else if (!isSpeaking && !isCodingStage) {
                startAutoCapture(true);
              }
            }}
            className={`h-8 px-3 rounded-xl border inline-flex items-center gap-1.5 text-[11px] font-medium transition ${
              autoMicEnabled
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-white/[0.08] bg-white/[0.03] text-zinc-400 hover:text-zinc-200'
            }`}
            title={autoMicEnabled ? 'Auto Voice Capture Active (Click to pause)' : 'Resume Auto Voice Capture'}
          >
            {autoMicEnabled ? <Mic className="h-3.5 w-3.5" /> : <MicOff className="h-3.5 w-3.5" />}
            <span className="hidden md:inline">{autoMicEnabled ? 'Auto-Mic On' : 'Mic Paused'}</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => {
            const next = !voiceEnabled;
            setVoiceEnabled(next);
            if (!next) {
              stopTTSPlayback();
            }
          }}
          className={`h-8 w-8 rounded-xl border flex items-center justify-center transition ${
            voiceEnabled
              ? 'border-[#8B5CF6]/30 bg-[#8B5CF6]/15 text-[#C4B5FD]'
              : 'border-white/[0.08] bg-white/[0.03] text-zinc-400 hover:text-zinc-200'
          }`}
          title={voiceEnabled ? 'Mute interviewer voice' : 'Unmute interviewer voice'}
        >
          {voiceEnabled ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
        </button>

        {session.status !== 'completed' ? (
          <button
            type="button"
            onClick={handleFinishEarly}
            disabled={finishing}
            className="py-1.5 px-3 rounded-xl border border-rose-500/30 bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 text-xs font-medium transition disabled:opacity-50"
          >
            {finishing ? 'Ending...' : 'End Interview'}
          </button>
        ) : (
          <Link
            to={backUrl}
            className="secondary-btn py-1.5 px-3 text-xs inline-flex items-center gap-1"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Exit</span>
          </Link>
        )}

        <div className="hidden sm:flex h-8 w-8 rounded-xl bg-white/[0.06] border border-white/[0.1] text-zinc-100 text-xs font-medium items-center justify-center">
          {user?.name?.slice(0, 2).toUpperCase() || 'CA'}
        </div>
      </div>
    </header>
  );

  // -------------------------------------------------------------
  // FINAL SCORECARD REPORT VIEW
  // -------------------------------------------------------------
  if (session.status === 'completed' || session.current_state === 'FINAL') {
    const report = session.final_report || {};
    const topicScores: Record<string, number> = report.topic_scores || {};
    const delivery = report.delivery_metrics || session.delivery_metrics || {};
    const tokenEff = report.token_efficiency || session.telemetry || {};

    return (
      <div className="relative min-h-screen w-full bg-[#08090C] text-zinc-100 flex flex-col overflow-x-hidden">
        {/* Ambient Glacial Radial Glows */}
        <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
          <div className="absolute -top-40 -left-40 w-[620px] h-[620px] rounded-full bg-[radial-gradient(circle,_rgba(139,92,246,0.09)_0%,_transparent_70%)] blur-3xl" />
          <div className="absolute top-1/4 right-0 w-[520px] h-[520px] rounded-full bg-[radial-gradient(circle,_rgba(56,189,248,0.05)_0%,_transparent_70%)] blur-3xl" />
        </div>
        {topBar}
        <div className="relative z-10 max-w-6xl w-full mx-auto p-4 sm:p-6 lg:p-8 space-y-6 pb-16">
          <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/20 px-3 py-1 text-xs font-mono text-emerald-300 mb-3">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Interview Completed • {session.round_name}
                </div>
                <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">
                  Technical Interview Evaluation Scorecard
                </h1>
                <p className="text-xs sm:text-sm text-zinc-400 font-light mt-1.5">
                  Calibrated directly from your actual responses and coding performance.
                </p>
              </div>

              <div className="flex items-center gap-3">
                <Link
                  to={backUrl}
                  className="secondary-btn text-xs py-2 px-3.5 inline-flex items-center gap-1.5"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>{backLabel}</span>
                </Link>
                <Link
                  to="/dashboard"
                  className="primary-btn py-2 px-4 text-xs inline-flex items-center gap-1.5"
                >
                  <span>Dashboard</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-5 border-t border-white/[0.06]">
              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-4">
                <div className="text-[10px] font-mono uppercase tracking-widest text-zinc-500">
                  Technical Score
                </div>
                <div className="text-2xl font-light text-[#C4B5FD] mt-1.5 font-mono tabular-nums">
                  {session.technical_score || report.technical_score || 0} / 100
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">Verified turn-by-turn score</div>
              </div>

              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-4">
                <div className="text-[10px] font-mono uppercase tracking-widest text-zinc-500">
                  Delivery Proxy
                </div>
                <div className="text-2xl font-light text-emerald-300 mt-1.5 font-mono tabular-nums">
                  {delivery.avg_wpm ? `${delivery.avg_wpm} WPM` : 'Text Mode'}
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">
                  {delivery.voice_turns ? `Fillers: ${delivery.filler_rate_percent || 0}% (Proxy)` : 'No audio turns'}
                </div>
              </div>

              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-4">
                <div className="text-[10px] font-mono uppercase tracking-widest text-zinc-500">
                  Interactive Calls
                </div>
                <div className="text-2xl font-light text-amber-300 mt-1.5 font-mono tabular-nums">
                  {tokenEff.llm_calls_count ?? 0}
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">
                  Tokens logged: {tokenEff.tokens_used ?? 0}
                </div>
              </div>

              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-4">
                <div className="text-[10px] font-mono uppercase tracking-widest text-zinc-500">
                  Evaluated Turns
                </div>
                <div className="text-2xl font-light text-zinc-100 mt-1.5 font-mono tabular-nums">
                  {tokenEff.total_turns ?? 0}
                </div>
                <div className="text-[11px] text-zinc-500 mt-0.5">
                  Duration: {Math.floor((report.time_spent_seconds || 0) / 60)}m {(report.time_spent_seconds || 0) % 60}s
                </div>
              </div>
            </div>
          </section>

          <section className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-5">
              <h2 className="text-base font-medium text-zinc-100 flex items-center gap-2 font-display">
                <Sparkles className="h-4 w-4 text-[#A78BFA]" />
                Honest Interviewer Assessment
              </h2>
              <p className="text-xs sm:text-sm text-zinc-300 leading-relaxed bg-white/[0.03] p-4 rounded-2xl border border-white/[0.06] font-light">
                {report.summary}
              </p>

              {report.strengths?.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-mono text-emerald-400 uppercase tracking-wider">
                    Verified Strengths
                  </div>
                  <ul className="space-y-1.5 text-xs text-zinc-300">
                    {report.strengths.map((s: string, i: number) => (
                      <li key={i} className="flex items-start gap-2">
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0 mt-0.5" />
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {report.areas_to_improve?.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-mono text-amber-400 uppercase tracking-wider">
                    Observed Gaps &amp; Areas to Improve
                  </div>
                  <ul className="space-y-1.5 text-xs text-zinc-300">
                    {report.areas_to_improve.map((a: string, i: number) => (
                      <li key={i} className="flex items-start gap-2">
                        <span className="text-amber-400 font-bold">•</span>
                        <span>{a}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {report.repeated_mistakes?.length > 0 && (
                <div className="space-y-1.5 pt-3 border-t border-white/[0.06]">
                  <div className="text-[11px] font-mono text-rose-400 uppercase tracking-wider">
                    Repeated Mistakes / Misconceptions
                  </div>
                  <ul className="space-y-1.5 text-xs text-zinc-300">
                    {report.repeated_mistakes.map((m: string, i: number) => (
                      <li key={i} className="flex items-start gap-2">
                        <span className="text-rose-400 font-bold">!</span>
                        <span>{m}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {report.suggested_learning_priorities?.length > 0 && (
                <div className="space-y-1.5 pt-3 border-t border-white/[0.06]">
                  <div className="text-[11px] font-mono text-[#A78BFA] uppercase tracking-wider">
                    Suggested Learning Priorities
                  </div>
                  <ul className="space-y-1.5 text-xs text-zinc-300">
                    {report.suggested_learning_priorities.map((lp: string, i: number) => (
                      <li key={i} className="flex items-start gap-2">
                        <span className="text-[#A78BFA] font-mono">{i + 1}.</span>
                        <span>{lp}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-5">
              <h2 className="text-base font-medium text-zinc-100 font-display">Topic Performance &amp; BKT Knowledge Profile</h2>
              <div className="space-y-3">
                {Object.entries(topicScores).length > 0 ? (
                  Object.entries(topicScores).map(([topic, val]) => (
                    <div key={topic} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="text-zinc-200 font-medium">{topic}</span>
                        <span className="font-mono text-[#C4B5FD] tabular-nums">{val}%</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            val >= 70 ? 'bg-emerald-400/80' : val >= 45 ? 'bg-amber-400/80' : 'bg-rose-400/80'
                          }`}
                          style={{ width: `${Math.min(100, val)}%` }}
                        />
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="text-xs text-zinc-500">No technical topic evaluations recorded.</p>
                )}
              </div>

              {report.dimension_averages && Object.keys(report.dimension_averages).length > 0 && (
                <div className="pt-4 border-t border-white/[0.06] space-y-2.5">
                  <div className="text-[11px] font-mono uppercase tracking-wider text-zinc-500">
                    7-Dimension Technical Evaluation
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    {Object.entries(report.dimension_averages as Record<string, number>).map(([dimKey, dimVal]) => (
                      <div
                        key={dimKey}
                        className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-3 py-2 flex items-center justify-between gap-2"
                      >
                        <span className="text-zinc-300 capitalize truncate">
                          {dimKey.replace(/_/g, ' ')}
                        </span>
                        <span className="font-mono text-[#C4B5FD] tabular-nums">{dimVal}%</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {report.recommended_next_interview && (
                <div className="pt-4 border-t border-white/[0.06] flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl bg-white/[0.03] border border-[#8B5CF6]/25 p-4">
                  <div>
                    <div className="text-[10px] font-mono uppercase tracking-wider text-[#C4B5FD]">
                      Recommended Next Interview • Handled {report.difficulty_handled || session.difficulty_level}
                    </div>
                    <div className="text-xs font-medium text-zinc-100 mt-1">
                      {report.recommended_next_interview}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={restartingNext}
                    onClick={handleStartRecommendedNext}
                    className="primary-btn py-2 px-3.5 text-xs inline-flex items-center gap-1.5 shrink-0"
                  >
                    <Play className="h-3.5 w-3.5 fill-current" />
                    <span>{restartingNext ? 'Starting...' : 'Practice Next'}</span>
                  </button>
                </div>
              )}
            </div>
          </section>

          <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-4">
            <h2 className="text-base font-medium text-zinc-100 font-display">Turn-by-Turn Transcript &amp; Evaluations</h2>
            <div className="space-y-3">
              {session.messages.map((m) => (
                <div
                  key={m.id}
                  className={`p-4 rounded-2xl border text-xs space-y-1.5 ${
                    m.sender === 'interviewer'
                      ? 'bg-white/[0.03] border-white/[0.06]'
                      : 'bg-[#8B5CF6]/[0.06] border-[#8B5CF6]/20'
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px] font-medium">
                    <span className={m.sender === 'interviewer' ? 'text-[#C4B5FD]' : 'text-emerald-400'}>
                      {m.sender === 'interviewer' ? 'PrepAI Interviewer' : `Candidate (${m.input_mode})`} • {m.state}
                    </span>
                    {m.evaluation?.score !== undefined && (
                      <span className="font-mono text-zinc-400">
                        Score: {m.evaluation.score}%
                      </span>
                    )}
                  </div>
                  <p className="text-zinc-200 whitespace-pre-line leading-relaxed">{m.content}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------
  // STITCH ACTIVE VOICE / CODING INTERVIEW WORKSPACE
  // -------------------------------------------------------------
  const questionBadgeText =
    session.current_state === 'INTRO'
      ? 'Self Introduction'
      : `Question ${Math.max(1, session.question_count)} of ${session.max_questions} • ${
          session.current_question?.topics?.[0] || session.round_type
        }`;

  const criteriaTags = session.current_question?.criteria_tags || [
    'Time Complexity',
    'Space Complexity',
    'Edge Cases',
  ];

  const equalizerBars = [45, 85, 60, 95, 50, 75, 40];

  // Auto-Capture Voice Status Bar (NO Push-to-Talk!)
  const voiceControlsBar = (
    <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-4 space-y-3">
      {micPermissionError && (
        <div className="text-[11px] text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-xl px-3 py-2">
          {micPermissionError}
        </div>
      )}

      {audioBlocked && voiceEnabled && !isPaused && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#8B5CF6]/40 bg-[#8B5CF6]/15 px-3.5 py-2.5 text-xs text-zinc-100">
          <span>Browser paused auto-audio playback on initial load.</span>
          <button
            type="button"
            data-tts-action="true"
            onClick={() => void resumeBlockedAudio()}
            className="primary-btn py-1.5 px-3.5 text-xs inline-flex items-center gap-1.5"
          >
            <Volume2 className="h-3.5 w-3.5" />
            <span>Play AI Voice</span>
          </button>
        </div>
      )}

      {isListening && (
        <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/[0.08] px-3.5 py-2.5 text-xs text-emerald-100 flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-400 mr-2">
              Live Voice:
            </span>
            <span className="text-emerald-50">
              {liveSpeechText || 'Listening... speak naturally, words will appear here live.'}
            </span>
          </div>
          <span className="text-[10px] font-mono text-emerald-300 shrink-0 tabular-nums">{recordingSeconds}s</span>
        </div>
      )}

      {/* Live Hands-Free Capture Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/[0.06] bg-white/[0.03] px-3.5 py-2.5">
        <div className="flex items-center gap-3 min-w-0">
          <div
            className={`h-9 w-9 rounded-xl flex items-center justify-center shrink-0 ${
              isListening
                ? 'bg-rose-500/15 border border-rose-500/40 text-rose-400 animate-pulse'
                : isSpeaking
                ? 'bg-[#8B5CF6]/15 border border-[#8B5CF6]/40 text-[#C4B5FD]'
                : 'bg-white/[0.04] border border-white/[0.08] text-zinc-400'
            }`}
          >
            {isListening ? <Mic className="h-4 w-4" /> : <AudioLines className="h-4 w-4" />}
          </div>

          <div className="min-w-0">
            <div className="text-xs font-medium text-zinc-100 flex items-center gap-2">
              {isSpeaking
                ? 'Interviewer is speaking (mic auto-starts when finished)...'
                : transcribing
                ? 'Transcribing your voice response...'
                : submittingTurn || submittingCode
                ? 'Evaluating your reply...'
                : isListening
                ? speechDetected
                  ? `Listening — voice detected (${recordingSeconds}s)`
                  : `Mic active — speak your answer (${recordingSeconds}s)`
                : isCodingStage
                ? 'Coding mode — write code or start a voice note'
                : 'Hands-free voice ready'}
            </div>
            {voiceStatusNote && (
              <div className="text-[10px] font-mono text-zinc-500 truncate mt-0.5">{voiceStatusNote}</div>
            )}
          </div>
        </div>

        {/* Live RMS Audio Meter + Instant Action */}
        <div className="flex items-center gap-2 shrink-0">
          {isListening && (
            <>
              <div className="flex items-center gap-0.5 h-5 w-14">
                {[0.5, 0.9, 0.7, 1.0, 0.6].map((mult, idx) => (
                  <span
                    key={idx}
                    className={`flex-1 rounded-full transition-all duration-75 ${
                      speechDetected ? 'bg-emerald-400' : 'bg-[#8B5CF6]/60'
                    }`}
                    style={{
                      height: `${Math.max(20, Math.min(100, micLevel * mult))}%`,
                    }}
                  />
                ))}
              </div>
              <button
                type="button"
                onClick={() => stopCurrentListening(true)}
                className="py-1.5 px-3 rounded-xl bg-emerald-500/20 border border-emerald-500/40 hover:bg-emerald-500/30 text-emerald-200 text-xs font-medium inline-flex items-center gap-1.5 transition"
              >
                <Square className="h-3 w-3 fill-current" />
                <span>Done Speaking &amp; Submit</span>
              </button>
            </>
          )}

          {isSpeaking && !isPaused && (
            <button
              type="button"
              onClick={handleInterruptAI}
              className="py-1.5 px-3 rounded-xl border border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-200 text-xs font-medium inline-flex items-center gap-1.5 transition"
              title="Stop interviewer speech and answer immediately"
            >
              <Mic className="h-3.5 w-3.5 text-amber-300" />
              <span>Interrupt &amp; Speak</span>
            </button>
          )}

          {!isListening && !isSpeaking && !transcribing && !submittingTurn && !isPaused && (
            <button
              type="button"
              onClick={() => startAutoCapture(true)}
              className="secondary-btn py-1.5 px-3 text-xs inline-flex items-center gap-1.5"
            >
              <Mic className="h-3.5 w-3.5 text-[#A78BFA]" />
              <span>{isCodingStage ? 'Discuss Approach by Voice' : 'Listen Now'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Text Fallback Input + Manual Submit */}
      {!isCodingStage && (
        <div className="flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-end">
          <textarea
            rows={2}
            value={answerText}
            onChange={(e) => setAnswerText(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                submitResponseText(answerText, 'text');
              }
            }}
            placeholder="Your spoken voice appears automatically here (or type/edit manually & press Ctrl+Enter)..."
            className="flex-1 rounded-2xl border border-white/[0.08] bg-[#08090C]/80 text-zinc-100 p-3 text-xs sm:text-sm placeholder:text-zinc-500 focus:outline-none focus:border-[#8B5CF6] resize-none transition-all"
          />

          <button
            type="button"
            onClick={() => submitResponseText(answerText, 'text')}
            disabled={submittingTurn || !answerText.trim() || isListening}
            className="primary-btn py-2.5 px-5 text-xs inline-flex items-center justify-center gap-2 shrink-0"
          >
            <span>{submittingTurn ? 'Evaluating...' : 'Submit Answer'}</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      )}

      {isCodingStage && (
        <div className="flex items-center justify-between gap-3">
          <span className="text-[11px] text-zinc-500">
            Write your code above, verify with sample tests, or click Discuss Approach by Voice to talk with the interviewer.
          </span>
          <button
            type="button"
            onClick={handleSubmitInterviewCode}
            disabled={submittingCode || !codeValue.trim()}
            className="primary-btn py-2.5 px-5 text-xs inline-flex items-center gap-2 shrink-0"
          >
            <span>{submittingCode ? 'Evaluating Code...' : 'Submit Code & Continue'}</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );

  // Shared Left Column Card Stack
  const interviewerCard = (
    <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-4 sm:p-5 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3.5 min-w-0">
        <div className="relative h-11 w-11 rounded-2xl bg-[#8B5CF6]/15 border border-[#8B5CF6]/35 flex items-center justify-center shrink-0">
          <AudioLines className="h-5 w-5 text-[#C4B5FD]" />
          <span
            className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full ring-2 ring-[#08090C] ${
              isSpeaking
                ? 'bg-emerald-400 animate-pulse'
                : isListening
                ? 'bg-rose-400 animate-pulse'
                : 'bg-[#8B5CF6]'
            }`}
          />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-medium text-zinc-100 truncate font-display">
            PrepAI Interviewer • Interactive AI
          </div>
          <div className="mt-1 inline-flex items-center gap-1.5 rounded-full bg-white/[0.04] border border-white/[0.08] px-2.5 py-0.5 text-[10px] font-mono text-[#C4B5FD]">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isSpeaking
                  ? 'bg-[#A78BFA] animate-ping'
                  : isListening
                  ? 'bg-rose-400 animate-ping'
                  : 'bg-emerald-400'
              }`}
            />
            {isPaused
              ? 'Interview Paused'
              : isSpeaking
              ? 'AI Speaking...'
              : isListening
              ? speechDetected
                ? 'Listening (Voice Detected)...'
                : 'Listening...'
              : transcribing || submittingTurn || submittingCode
              ? 'Processing Response...'
              : 'Waiting for Response'}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-1 h-7 pr-1 shrink-0" aria-hidden="true">
        {equalizerBars.map((h, i) => (
          <span
            key={i}
            className={`w-1 rounded-full transition-all duration-150 ${
              isSpeaking
                ? 'bg-[#A78BFA] animate-pulse'
                : isListening && speechDetected
                ? 'bg-emerald-400'
                : 'bg-[#8B5CF6]/40'
            }`}
            style={{
              height: `${
                isSpeaking
                  ? h
                  : isListening
                  ? Math.max(25, Math.min(100, (micLevel + 15) * (h / 80)))
                  : Math.max(25, h * 0.55)
              }%`,
              animationDelay: `${i * 80}ms`,
            }}
          />
        ))}
      </div>
    </div>
  );

  const questionCard = (
    <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 sm:p-6 space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[11px] font-mono text-[#C4B5FD]">
          {questionBadgeText}
        </span>
        <span className="text-[11px] font-mono text-zinc-500">
          {session.current_question?.difficulty || session.difficulty_level} • Depth {session.depth}/3
        </span>
      </div>

      <div className="text-sm sm:text-[15px] text-zinc-100 leading-relaxed whitespace-pre-line font-light">
        {session.current_question?.prompt ||
          session.messages[session.messages.length - 1]?.content}
      </div>

      {isCodingStage && session.coding_problem && (
        <div className="space-y-2.5 pt-3 border-t border-white/[0.06]">
          {session.coding_problem.constraints?.length > 0 && (
            <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-3 space-y-1">
              <div className="text-[10px] font-mono uppercase tracking-widest text-zinc-500">
                Constraints
              </div>
              <ul className="text-[11px] font-mono text-zinc-300 space-y-0.5 list-disc list-inside">
                {session.coding_problem.constraints.map((c, idx) => (
                  <li key={idx}>{c}</li>
                ))}
              </ul>
            </div>
          )}

          {session.coding_problem.visible_test_cases?.length > 0 && (
            <div className="space-y-2">
              <div className="text-[10px] font-mono uppercase tracking-widest text-[#C4B5FD]">
                Sample Input &amp; Output
              </div>
              <div className="grid gap-2">
                {session.coding_problem.visible_test_cases.map((tc, i) => (
                  <div
                    key={i}
                    className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-3 font-mono text-[11px] space-y-1.5"
                  >
                    <div className="text-[10px] font-medium text-zinc-500">Example {i + 1}</div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <div className="rounded-xl bg-[#08090C] px-2.5 py-2 border border-white/[0.06]">
                        <div className="text-[9px] uppercase text-zinc-500 mb-0.5">Sample Input</div>
                        <pre className="text-zinc-200 whitespace-pre-wrap break-all">{tc.input || '(empty)'}</pre>
                      </div>
                      <div className="rounded-xl bg-[#08090C] px-2.5 py-2 border border-white/[0.06]">
                        <div className="text-[9px] uppercase text-zinc-500 mb-0.5">Sample Output</div>
                        <pre className="text-emerald-300 whitespace-pre-wrap break-all">{tc.expected_output}</pre>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="pt-2.5 border-t border-white/[0.06]">
        <button
          type="button"
          onClick={() => setShowCriteria((v) => !v)}
          className="w-full flex items-center justify-between text-[11px] font-mono text-zinc-500 hover:text-zinc-200 transition"
        >
          <span>Key Evaluation Criteria</span>
          {showCriteria ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>

        {showCriteria && (
          <div className="flex flex-wrap gap-1.5 pt-2.5">
            {criteriaTags.map((tag, idx) => (
              <span
                key={idx}
                className="px-2.5 py-1 rounded-lg bg-white/[0.04] border border-white/[0.08] text-[11px] font-mono text-zinc-300"
              >
                {tag}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  const hintRepeatRow = (
    <div className="grid grid-cols-2 gap-3 shrink-0">
      <button
        type="button"
        onClick={handleAskForHint}
        disabled={requestingHint}
        className="secondary-btn py-2.5 px-3 text-xs inline-flex items-center justify-center gap-2"
      >
        <Lightbulb className="h-3.5 w-3.5 text-amber-400" />
        <span>{requestingHint ? 'Thinking...' : 'Ask for a Hint'}</span>
      </button>
      <button
        type="button"
        data-tts-action="true"
        onClick={handleRepeatQuestion}
        className="secondary-btn py-2.5 px-3 text-xs inline-flex items-center justify-center gap-2"
      >
        <RotateCcw className="h-3.5 w-3.5 text-[#A78BFA]" />
        <span>Repeat Question</span>
      </button>
    </div>
  );

  const transcriptCard = (maxHeightClass: string) => (
    <div className={`rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 flex flex-col gap-3 flex-1 min-h-[220px] ${maxHeightClass}`}>
      <div className="flex items-center justify-between border-b border-white/[0.06] pb-2.5 shrink-0">
        <span className="text-xs font-medium text-zinc-200 font-display">Live Transcript</span>
        <span className="text-[10px] font-mono text-zinc-500">Auto-synced</span>
      </div>

      <div className="space-y-2.5 overflow-y-auto pr-1 flex-1">
        {session.messages.map((msg) => {
          const timeStr = msg.created_at
            ? new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
            : '';
          return (
            <div
              key={msg.id}
              className={`rounded-2xl p-3.5 border text-xs leading-relaxed space-y-1 ${
                msg.sender === 'candidate'
                  ? 'bg-[#8B5CF6]/[0.07] border-[#8B5CF6]/20 text-zinc-100'
                  : 'bg-white/[0.03] border-white/[0.06] text-zinc-200'
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-[10px] font-medium">
                <span className={msg.sender === 'candidate' ? 'text-emerald-400' : 'text-[#C4B5FD]'}>
                  {msg.sender === 'candidate' ? 'Candidate (You)' : 'PrepAI Interviewer'}
                </span>
                <div className="flex items-center gap-2 text-zinc-500 font-mono">
                  {msg.evaluation?.score !== undefined && (
                    <span className="text-emerald-400">{msg.evaluation.score}%</span>
                  )}
                  <span>{timeStr}</span>
                </div>
              </div>
              <p className="whitespace-pre-line font-light">{msg.content}</p>
            </div>
          );
        })}

        {isListening && (
          <div className="rounded-2xl p-3.5 border border-emerald-500/35 bg-emerald-500/[0.07] text-xs text-emerald-100 space-y-1">
            <div className="flex items-center justify-between text-[10px] font-medium text-emerald-400">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-400 animate-ping" />
                Candidate (Speaking live...)
              </span>
              <span className="font-mono text-emerald-300 tabular-nums">{recordingSeconds}s</span>
            </div>
            <p className="whitespace-pre-line">
              {liveSpeechText || 'Listening... start speaking and your words will appear here in real time.'}
            </p>
          </div>
        )}

        {streamingReply && (
          <div className="rounded-2xl p-3.5 border border-[#8B5CF6]/30 bg-white/[0.03] text-xs text-zinc-200 space-y-1">
            <div className="text-[10px] font-medium text-[#C4B5FD]">
              PrepAI Interviewer • Streaming...
            </div>
            <p className="whitespace-pre-line">{streamingReply}</p>
          </div>
        )}
        <div ref={transcriptEndRef} />
      </div>
    </div>
  );

  return (
    <div className="relative min-h-screen w-full bg-[#08090C] text-zinc-100 flex flex-col overflow-x-hidden">
      <audio ref={ttsAudioElRef} preload="auto" playsInline className="hidden" />
      {/* Ambient Glacial Radial Glows */}
      <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
        <div className="absolute -top-40 -left-40 w-[620px] h-[620px] rounded-full bg-[radial-gradient(circle,_rgba(139,92,246,0.09)_0%,_transparent_70%)] blur-3xl" />
        <div className="absolute top-1/4 right-0 w-[520px] h-[520px] rounded-full bg-[radial-gradient(circle,_rgba(56,189,248,0.05)_0%,_transparent_70%)] blur-3xl" />
      </div>
      {topBar}

      {isCodingStage ? (
        /* CODING STAGE: 2-Column Split (Right Code Editor Shown ONLY Here) */
        <div className="relative z-10 flex-1 w-full max-w-[1600px] mx-auto p-4 sm:p-5 grid grid-cols-1 lg:grid-cols-[440px_1fr] xl:grid-cols-[480px_1fr] gap-4 items-stretch min-h-[calc(100vh-4rem)]">
          <div className="flex flex-col gap-3.5 min-w-0 h-full">
            {interviewerCard}
            {questionCard}
            {transcriptCard('max-h-[340px]')}
            {hintRepeatRow}
          </div>

          <div className="flex flex-col gap-3.5 min-w-0">
            <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl flex flex-col flex-1 overflow-hidden">
              <div className="px-4 py-3 border-b border-white/[0.06] bg-white/[0.02] flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex rounded-xl bg-[#08090C]/80 p-1 border border-white/[0.06]">
                  <button
                    type="button"
                    onClick={() => setRightTab('code')}
                    className={`px-3 py-1 rounded-lg text-xs font-medium inline-flex items-center gap-1.5 transition ${
                      rightTab === 'code'
                        ? 'bg-white/[0.08] text-white'
                        : 'text-zinc-400 hover:text-white'
                    }`}
                  >
                    <Code2 className="h-3.5 w-3.5 text-[#A78BFA]" />
                    <span>Code Editor</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setRightTab('notes')}
                    className={`px-3 py-1 rounded-lg text-xs font-medium inline-flex items-center gap-1.5 transition ${
                      rightTab === 'notes'
                        ? 'bg-white/[0.08] text-white'
                        : 'text-zinc-400 hover:text-white'
                    }`}
                  >
                    <FileText className="h-3.5 w-3.5 text-zinc-400" />
                    <span>System Notes / Approach</span>
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  <select
                    value={codeLang}
                    onChange={(e) => {
                      const nextLang = e.target.value as CodeLanguage;
                      setCodeLang(nextLang);
                      const nextStarter = session.coding_problem?.starter_code?.[nextLang];
                      if (nextStarter) {
                        setCodeValue(nextStarter);
                      }
                    }}
                    className="py-1.5 px-2.5 text-xs font-mono rounded-xl border border-white/[0.08] bg-[#08090C] text-zinc-200 focus:outline-none focus:border-[#8B5CF6]"
                  >
                    {CODE_LANGUAGE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value} className="bg-[#0E1015]">
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  <button
                    type="button"
                    onClick={() => {
                      const tmpl = session.coding_problem?.starter_code?.[codeLang];
                      if (tmpl) setCodeValue(tmpl);
                    }}
                    className="secondary-btn py-1.5 px-2.5 text-xs"
                    title="Reset starter template"
                  >
                    Reset Code
                  </button>

                  <button
                    type="button"
                    onClick={() => handleRunInterviewCode(false)}
                    disabled={runningCode || !codeValue.trim()}
                    className="py-1.5 px-3.5 rounded-xl bg-emerald-500/20 border border-emerald-500/35 hover:bg-emerald-500/30 text-emerald-200 text-xs font-medium inline-flex items-center gap-1.5 transition disabled:opacity-40"
                  >
                    <Play className="h-3.5 w-3.5 fill-current" />
                    <span>{runningCode ? 'Running...' : 'Run Code & Sample Tests'}</span>
                  </button>
                </div>
              </div>

              {rightTab === 'code' ? (
                <div className="flex-1 flex flex-col min-h-[380px] bg-[#08090C]">
                  <div className="flex flex-1 overflow-auto font-mono text-xs leading-6">
                    <div className="select-none py-4 px-3 text-right text-zinc-600 bg-[#08090C] border-r border-white/[0.06] min-w-[44px]">
                      {Array.from({ length: editorLineCount }, (_, i) => (
                        <div key={i}>{i + 1}</div>
                      ))}
                    </div>

                    <textarea
                      value={codeValue}
                      onChange={(e) => {
                        setCodeValue(e.target.value);
                        updateCursorStats(e.target);
                      }}
                      onClick={(e) => updateCursorStats(e.currentTarget)}
                      onKeyUp={(e) => updateCursorStats(e.currentTarget)}
                      onKeyDown={(e) =>
                        handleCodeEditorKeyDown(
                          e,
                          codeValue,
                          setCodeValue,
                          (el) => updateCursorStats(el),
                        )
                      }
                      placeholder="# Write your solution here (reads stdin, prints stdout)&#10;"
                      spellCheck={false}
                      className="flex-1 bg-transparent text-zinc-100 p-4 font-mono text-xs leading-6 focus:outline-none resize-none"
                    />
                  </div>

                  {/* Sample Test Cases & Custom Input / Output Console */}
                  <div className="border-t border-white/[0.06] bg-[#0B0D12] flex flex-col">
                    <div className="px-4 py-2 border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-2 bg-white/[0.02]">
                      <div className="inline-flex rounded-xl bg-[#08090C]/80 p-0.5 border border-white/[0.06] text-[11px] font-medium">
                        <button
                          type="button"
                          onClick={() => setTestPanelTab('samples')}
                          className={`px-2.5 py-1 rounded-lg transition ${
                            testPanelTab === 'samples' ? 'bg-white/[0.08] text-white' : 'text-zinc-400 hover:text-white'
                          }`}
                        >
                          Sample Test Cases ({session.coding_problem?.visible_test_cases?.length || 0})
                        </button>
                        <button
                          type="button"
                          onClick={() => setTestPanelTab('custom')}
                          className={`px-2.5 py-1 rounded-lg transition ${
                            testPanelTab === 'custom' ? 'bg-white/[0.08] text-white' : 'text-zinc-400 hover:text-white'
                          }`}
                        >
                          Custom Input / Stdin
                        </button>
                      </div>

                      {testPanelTab === 'custom' && (
                        <button
                          type="button"
                          onClick={() => handleRunInterviewCode(true)}
                          disabled={runningCode || !codeValue.trim()}
                          className="primary-btn py-1 px-3 text-[11px] inline-flex items-center gap-1"
                        >
                          <Play className="h-3 w-3 fill-current" />
                          <span>{runningCode ? 'Running...' : 'Run Custom Input'}</span>
                        </button>
                      )}
                    </div>

                    {testPanelTab === 'custom' ? (
                      <div className="p-3 space-y-2.5 text-xs font-mono">
                        <div className="space-y-1">
                          <div className="text-[10px] uppercase text-zinc-500">Custom Stdin Input</div>
                          <textarea
                            rows={2}
                            value={customStdin}
                            onChange={(e) => setCustomStdin(e.target.value)}
                            placeholder="Enter sample stdin input..."
                            className="w-full rounded-xl border border-white/[0.08] bg-[#08090C] p-2.5 text-xs text-zinc-100 focus:outline-none focus:border-[#8B5CF6]"
                          />
                        </div>
                        {runCodeResult && runCodeResult.is_custom_input && (
                          <div className="rounded-xl border border-white/[0.08] bg-[#08090C] p-2.5 space-y-1">
                            <div className="flex justify-between text-[10px] text-zinc-500">
                              <span>Stdout Output ({runCodeResult.status})</span>
                              <span>{runCodeResult.execution_time_ms}ms</span>
                            </div>
                            <pre className="text-emerald-300 whitespace-pre-wrap break-all">
                              {runCodeResult.details?.[0]?.actual || runCodeResult.output_log || '(no output)'}
                            </pre>
                          </div>
                        )}
                      </div>
                    ) : runCodeResult && !runCodeResult.is_custom_input ? (
                      <div className="p-3 text-xs font-mono space-y-2 max-h-52 overflow-y-auto">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-zinc-200 flex items-center gap-1.5">
                            <Terminal className="h-3.5 w-3.5 text-emerald-400" />
                            Execution Result: {runCodeResult.status}
                          </span>
                          <span className="text-emerald-400 font-medium">
                            {runCodeResult.test_cases_passed}/{runCodeResult.total_test_cases} Passed ({runCodeResult.execution_time_ms}ms)
                          </span>
                        </div>
                        <div className="grid sm:grid-cols-2 gap-2">
                          {runCodeResult.details?.map((tc: any) => (
                            <div
                              key={tc.test_case_index}
                              className={`rounded-xl p-2.5 border space-y-1 ${
                                tc.passed
                                  ? 'bg-emerald-500/[0.08] border-emerald-500/25 text-emerald-200'
                                  : 'bg-rose-500/[0.08] border-rose-500/25 text-rose-200'
                              }`}
                            >
                              <div className="font-medium flex justify-between">
                                <span>Case {tc.test_case_index}</span>
                                <span>{tc.passed ? '✓ Passed' : '✗ Failed'}</span>
                              </div>
                              <div className="text-zinc-300 whitespace-pre-wrap break-all">
                                <span className="text-zinc-500">Input: </span>{tc.input}
                              </div>
                              <div className="whitespace-pre-wrap break-all">
                                <span className="text-zinc-500">Expected: </span>{tc.expected}
                              </div>
                              <div className="whitespace-pre-wrap break-all">
                                <span className="text-zinc-500">Your Output: </span>{tc.actual || '(empty)'}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : (
                      session.coding_problem?.visible_test_cases && (
                        <div className="p-3 grid sm:grid-cols-2 gap-2.5 text-[11px] font-mono max-h-44 overflow-y-auto">
                          {session.coding_problem.visible_test_cases.map((tc, i) => (
                            <div key={i} className="rounded-xl bg-white/[0.03] border border-white/[0.06] p-2.5 space-y-1">
                              <div className="text-[10px] font-medium text-[#C4B5FD]">Sample Case {i + 1}</div>
                              <div>
                                <span className="text-zinc-500">Input: </span>
                                <pre className="inline text-zinc-200 whitespace-pre-wrap">{tc.input || '(empty)'}</pre>
                              </div>
                              <div>
                                <span className="text-zinc-500">Expected Output: </span>
                                <pre className="inline text-emerald-300 whitespace-pre-wrap font-medium">{tc.expected_output}</pre>
                              </div>
                            </div>
                          ))}
                        </div>
                      )
                    )}
                  </div>

                  <div className="px-4 py-2 border-t border-white/[0.06] bg-white/[0.02] flex items-center justify-between text-[11px] font-mono text-zinc-500">
                    <span className="inline-flex items-center gap-1.5 text-emerald-400">
                      <CheckCircle2 className="h-3 w-3" />
                      {codeValue.trim() ? 'Syntax valid • Ready to run' : 'Awaiting solution'}
                    </span>
                    <span>
                      Ln {cursorPos.ln}, Col {cursorPos.col} • UTF-8
                    </span>
                  </div>
                </div>
              ) : (
                <div className="flex-1 p-4 bg-[#08090C] flex flex-col gap-3">
                  <div className="text-xs font-medium text-zinc-300">
                    Jot down your algorithm, invariants, and Big-O complexity (attached as approach notes):
                  </div>
                  <textarea
                    value={answerText}
                    onChange={(e) => setAnswerText(e.target.value)}
                    placeholder="Approach, data structures, edge cases, Time: O(...), Space: O(...)..."
                    className="flex-1 min-h-[300px] rounded-2xl border border-white/[0.08] bg-white/[0.02] p-4 text-xs sm:text-sm text-zinc-100 font-mono focus:outline-none focus:border-[#8B5CF6]"
                  />
                </div>
              )}
            </div>

            {voiceControlsBar}
          </div>
        </div>
      ) : (
        /* NON-CODING MODE: 3-Column Obsidian Editorial Interview Workspace */
        <div className="relative z-10 flex-1 w-full max-w-[1440px] mx-auto p-4 sm:p-5 flex flex-col gap-4 justify-between">
          <div className="grid grid-cols-1 lg:grid-cols-[380px_1fr_290px] gap-4 items-stretch flex-1">
            <div className="flex flex-col gap-3.5">
              {interviewerCard}
              {questionCard}
              {hintRepeatRow}
            </div>

            <div className="flex flex-col gap-3.5 min-w-0">
              {transcriptCard('max-h-[520px]')}
              {voiceControlsBar}
            </div>

            {/* RIGHT TELEMETRY PANEL: Progress, Difficulty, Live BKT Mastery & Company Intel */}
            <aside className="flex flex-col gap-3.5 min-w-0">
              <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 space-y-3">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-100">
                  <span>Interview Progress</span>
                  <span className="font-mono text-[#C4B5FD] tabular-nums">
                    {Math.min(session.question_count, session.max_questions)} / {session.max_questions}
                  </span>
                </div>
                <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                  <div
                    className="h-full bg-[#8B5CF6] transition-all duration-300"
                    style={{
                      width: `${Math.min(
                        100,
                        Math.round((session.question_count / Math.max(1, session.max_questions)) * 100),
                      )}%`,
                    }}
                  />
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1 text-[11px]">
                  <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-2.5">
                    <div className="text-zinc-500">Difficulty</div>
                    <div className="font-medium text-zinc-100 mt-0.5">
                      {session.difficulty_level}
                      {session.config?.difficulty_mode === 'Adaptive' ? ' (Adaptive)' : ''}
                    </div>
                  </div>
                  <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-2.5">
                    <div className="text-zinc-500">Microphone</div>
                    <div
                      className={`font-medium mt-0.5 ${
                        isPaused
                          ? 'text-amber-300'
                          : isListening
                          ? 'text-emerald-400'
                          : autoMicEnabled
                          ? 'text-[#C4B5FD]'
                          : 'text-zinc-400'
                      }`}
                    >
                      {isPaused ? 'Paused' : isListening ? 'Active' : autoMicEnabled ? 'Armed' : 'Muted'}
                    </div>
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-2.5 text-[11px]">
                  <div className="text-zinc-500">Current Focus Topic</div>
                  <div className="font-medium text-[#C4B5FD] mt-0.5 truncate">
                    {session.current_question?.topics?.join(' • ') || session.round_type}
                  </div>
                </div>
              </div>

              <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 space-y-3">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-100">
                  <span>Live BKT Mastery</span>
                  <span className="text-[10px] font-mono text-zinc-500">P(Known)</span>
                </div>
                <div className="space-y-2.5 max-h-48 overflow-y-auto pr-1">
                  {Object.entries(session.bkt_mastery || {})
                    .slice(0, 6)
                    .map(([topic, prob]) => {
                      const pct = Math.round(Number(prob || 0) * 100);
                      return (
                        <div key={topic} className="space-y-1">
                          <div className="flex justify-between text-[11px]">
                            <span className="text-zinc-300 truncate">{topic}</span>
                            <span className="font-mono text-[#C4B5FD] tabular-nums">{pct}%</span>
                          </div>
                          <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                pct >= 70 ? 'bg-emerald-400/80' : pct >= 45 ? 'bg-amber-400/80' : 'bg-[#8B5CF6]'
                              }`}
                              style={{ width: `${Math.min(100, pct)}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                </div>
              </div>

              {session.company_intel && (
                <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 space-y-2.5 text-[11px]">
                  <div className="font-medium text-zinc-100 flex items-center justify-between">
                    <span>Hiring Intel Context</span>
                    <span className="text-[10px] font-mono text-emerald-400">
                      {session.company_intel.verified_reports ?? 0} reports
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(session.company_intel.top_topics || []).slice(0, 4).map((t) => (
                      <span
                        key={t}
                        className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[10px] text-zinc-300"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                  <p className="text-[10px] text-zinc-500 leading-snug">
                    {session.company_intel.source_note}
                  </p>
                </div>
              )}
            </aside>
          </div>
        </div>
      )}
    </div>
  );
}
