// Copy of frontend/shared/chat/call-sounds.ts (the Client app has no shared alias). Keep in sync.
/*
 * Every sound in the apps is one of the owner's two files (2026-12-05: "old ringtone vastundhi"):
 * public/sounds/call-ringtone.mp3 rings for a call (incoming, and the caller waiting), and
 * public/sounds/message-tone.mp3 plays for everything short (messages, mail, notifications such as
 * a task assigned, someone joining or leaving a call, the call ending). The old built-in tones are
 * gone: if the browser refuses the file, the same file is played through Web Audio instead.
 *
 * Browsers keep sound off until the person clicks on the page. The call page's Join button calls
 * unlockSounds(), which also lets the other people's voices play.
 */

let context: AudioContext | null = null;

/** The shared audio context (also used to measure who is speaking). */
export function audioContext(): AudioContext | null {
  try {
    context = context ?? new AudioContext();
    if (context.state === "suspended") void context.resume().catch(() => undefined);
    return context;
  } catch {
    return null;
  }
}

/** Call from a click: turns sound on for this tab. */
export function unlockSounds(): void {
  audioContext();
}

/*
 * The owner's own ringtones (2026-12-04, from the Ringtones folder): public/sounds/ in every app.
 */
const RINGTONE_SRC = "/sounds/call-ringtone.mp3";
const MESSAGE_TONE_SRC = "/sounds/message-tone.mp3";

const files: Record<string, HTMLAudioElement> = {};

function soundFile(src: string): HTMLAudioElement | null {
  if (typeof Audio === "undefined") return null;
  files[src] = files[src] ?? Object.assign(new Audio(src), { preload: "auto" });
  return files[src];
}

/* The same files decoded for Web Audio, used when the browser refuses to play the <audio> file. */
const buffers: Record<string, Promise<AudioBuffer | null>> = {};

function decoded(src: string): Promise<AudioBuffer | null> {
  const audio = audioContext();
  if (!audio) return Promise.resolve(null);
  buffers[src] =
    buffers[src] ??
    fetch(src)
      .then((response) => response.arrayBuffer())
      .then((data) => audio.decodeAudioData(data))
      .catch(() => {
        delete buffers[src];
        return null;
      });
  return buffers[src];
}

/** Plays the file through Web Audio; returns a stop function. Silent if sound is still locked. */
function playDecoded(src: string, loop: boolean, volume: number): () => void {
  let source: AudioBufferSourceNode | null = null;
  let stopped = false;
  void decoded(src).then((buffer) => {
    const audio = audioContext();
    if (stopped || !buffer || !audio) return;
    source = audio.createBufferSource();
    source.buffer = buffer;
    source.loop = loop;
    const gain = audio.createGain();
    gain.gain.value = volume;
    source.connect(gain).connect(audio.destination);
    source.start();
  });
  return () => {
    stopped = true;
    try {
      source?.stop();
    } catch {
      // Already stopped.
    }
  };
}

/** Plays one of the owner's files; a looping one plays until the returned function is called. */
function playOwn(src: string, loop: boolean, volume = 1): () => void {
  const file = soundFile(src);
  if (!file) return playDecoded(src, loop, volume);
  let stopFallback: (() => void) | null = null;
  let stopped = false;
  file.loop = loop;
  file.muted = false;
  file.volume = volume;
  file.currentTime = 0;
  void file.play().catch(() => {
    if (!stopped) stopFallback = playDecoded(src, loop, volume);
  });
  return () => {
    stopped = true;
    stopFallback?.();
    if (loop) {
      file.pause();
      file.currentTime = 0;
      file.loop = false;
    }
  };
}

let primed = false;

/**
 * Safari plays a sound file later only if it was started once from a click: on the first click or
 * key press, each file is played silently for a moment so it may ring later without a click. The
 * files are also decoded for Web Audio then, so the fallback is ready.
 */
export function primeSoundFiles(): void {
  if (primed || typeof window === "undefined") return;
  const prime = () => {
    if (primed) return;
    primed = true;
    audioContext();
    for (const src of [RINGTONE_SRC, MESSAGE_TONE_SRC]) {
      void decoded(src);
      const file = soundFile(src);
      if (!file || !file.paused) continue;
      file.muted = true;
      void file
        .play()
        .then(() => {
          // A real ring may have started meanwhile: only reset a file that is still silent.
          if (!file.muted) return;
          file.pause();
          file.currentTime = 0;
          file.muted = false;
        })
        .catch(() => {
          file.muted = false;
        });
    }
  };
  window.addEventListener("pointerdown", prime, { once: true, capture: true });
  window.addEventListener("keydown", prime, { once: true, capture: true });
}

/** Incoming call: loops the owner's call ringtone until the returned function is called. */
export function startRingtone(): () => void {
  return playOwn(RINGTONE_SRC, true);
}

/** The caller waiting for the other side to pick up: the same ringtone, softer. */
export function startRingback(): () => void {
  return playOwn(RINGTONE_SRC, true, 0.45);
}

/** Anything short: plays the owner's message tone once (from the start if one is playing). */
export function playMessageTone(): void {
  playOwn(MESSAGE_TONE_SRC, false);
}

/** Sounds inside a call: all the owner's message tone (no built-in tones any more). */
export const sounds = {
  join: playMessageTone,
  leave: playMessageTone,
  knock: playMessageTone,
  admitted: playMessageTone,
  hand: playMessageTone,
  message: playMessageTone,
  end: playMessageTone,
};
