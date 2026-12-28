// Shared SPA Audio Unlock & Web Audio MP3 Playback Utility
// Keeps a single AudioContext unlocked across React route transitions and async network calls
// so AI interviewer TTS plays automatically on Q1 and all subsequent turns (desktop & mobile).

let sharedAudioCtx: AudioContext | null = null;
let sharedHtmlAudio: HTMLAudioElement | null = null;
let unlockedOnce = false;
let activeBufferSource: AudioBufferSourceNode | null = null;

function getAudioCtxClass(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null;
  return window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext || null;
}

export function getSharedPlaybackContext(): AudioContext | null {
  const Ctx = getAudioCtxClass();
  if (!Ctx) return null;
  if (!sharedAudioCtx || sharedAudioCtx.state === 'closed') {
    sharedAudioCtx = new Ctx();
  }
  return sharedAudioCtx;
}

export function getSharedHtmlAudio(): HTMLAudioElement | null {
  if (typeof window === 'undefined') return null;
  if (!sharedHtmlAudio) {
    sharedHtmlAudio = new Audio();
    sharedHtmlAudio.preload = 'auto';
    (sharedHtmlAudio as HTMLAudioElement & { playsInline?: boolean }).playsInline = true;
  }
  return sharedHtmlAudio;
}

/**
 * Call synchronously inside ANY click/tap/keydown handler (especially "Start Interview")
 * BEFORE any async fetch/navigation. Keeps Web Audio AudioContext in `'running'` state
 * permanently across routes and async TTS synthesis delays.
 */
export function unlockAudioSync(): void {
  try {
    const ctx = getAudioCtxClass() ? getSharedPlaybackContext() : null;
    if (ctx) {
      if (ctx.state === 'suspended') {
        void ctx.resume().catch(() => {});
      }
      // Play a silent 1-sample buffer to lock in iOS Safari / Android Chrome / Desktop activation
      try {
        const buf = ctx.createBuffer(1, 1, 22050);
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.connect(ctx.destination);
        src.start(0);
      } catch {
        // ignore if already running
      }
    }

    const el = getSharedHtmlAudio();
    if (el && !unlockedOnce && el.paused && !el.src) {
      unlockedOnce = true;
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
          unlockedOnce = false;
        });
      }
    }
  } catch {
    // ignore browser quirks
  }
}

export function stopActiveWebAudio(): void {
  if (activeBufferSource) {
    try {
      activeBufferSource.onended = null;
      activeBufferSource.stop(0);
      activeBufferSource.disconnect();
    } catch {
      // ignore if already stopped
    }
    activeBufferSource = null;
  }
}

/**
 * Plays synthesized MP3 bytes via Web Audio API when AudioContext is unlocked (`'running'`),
 * avoiding HTMLMediaElement `.load()` autoplay re-locking across async turns.
 */
export async function playMp3BufferViaWebAudio(
  mp3ArrayBuffer: ArrayBuffer,
  onEnded: () => void,
  onBlockedOrError: (reason: 'blocked' | 'error') => void,
): Promise<boolean> {
  const ctx = getSharedPlaybackContext();
  if (!ctx) {
    onBlockedOrError('error');
    return false;
  }

  try {
    if (ctx.state === 'suspended') {
      await ctx.resume();
    }
  } catch {
    // check state below
  }

  if (ctx.state !== 'running') {
    onBlockedOrError('blocked');
    return false;
  }

  try {
    stopActiveWebAudio();
    const audioBuf = await ctx.decodeAudioData(mp3ArrayBuffer.slice(0));
    if (ctx.state !== 'running') {
      onBlockedOrError('blocked');
      return false;
    }
    const source = ctx.createBufferSource();
    source.buffer = audioBuf;
    source.connect(ctx.destination);
    activeBufferSource = source;
    source.onended = () => {
      if (activeBufferSource === source) {
        activeBufferSource = null;
      }
      onEnded();
    };
    source.start(0);
    return true;
  } catch {
    onBlockedOrError('error');
    return false;
  }
}
