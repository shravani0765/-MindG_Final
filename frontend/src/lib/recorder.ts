// Microphone recording for voice check-ins. The microphone is opened only when the user taps the
// mic button, and every track is stopped the moment recording ends, is cancelled, or fails.

export const MAX_RECORD_SECONDS = 60;

const MIME_TYPES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"];

export function canRecord(): boolean {
  return typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
}

function pickMimeType(): string | undefined {
  return MIME_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
}

/** A plain-language message for a getUserMedia failure. */
export function mediaErrorText(e: unknown, device: "microphone" | "camera"): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return `Your browser blocked the ${device}. You can allow it for this site in the browser's settings, or keep typing.`;
  if (name === "NotFoundError" || name === "OverconstrainedError") return `I couldn't find a ${device} on this device.`;
  if (name === "NotReadableError") return `The ${device} is being used by another app. Close it and try again.`;
  return `The ${device} didn't start. You can keep typing instead.`;
}

export class Recording {
  private chunks: Blob[] = [];
  private timer: number | undefined;
  private done: Promise<Blob>;
  readonly startedAt = performance.now();

  private constructor(
    private stream: MediaStream,
    private recorder: MediaRecorder,
    onAutoStop: (self: Recording) => void,
  ) {
    this.done = new Promise((resolve, reject) => {
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) this.chunks.push(e.data);
      };
      recorder.onstop = () => {
        this.release();
        resolve(new Blob(this.chunks, { type: recorder.mimeType || "audio/webm" }));
      };
      recorder.onerror = () => {
        this.release();
        reject(new Error("Recording failed."));
      };
    });
    // Stops this recording only; cleared by stop() and cancel().
    this.timer = window.setTimeout(() => onAutoStop(this), MAX_RECORD_SECONDS * 1000);
    recorder.start(250);
  }

  static async start(onAutoStop: (self: Recording) => void): Promise<Recording> {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    try {
      const mimeType = pickMimeType();
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 32_000 } : undefined);
      return new Recording(stream, recorder, onAutoStop);
    } catch (e) {
      stream.getTracks().forEach((t) => t.stop());
      throw e;
    }
  }

  get seconds(): number {
    return (performance.now() - this.startedAt) / 1000;
  }

  stop(): Promise<Blob> {
    window.clearTimeout(this.timer);
    if (this.recorder.state !== "inactive") this.recorder.stop();
    return this.done;
  }

  cancel(): void {
    this.recorder.ondataavailable = null;
    if (this.recorder.state !== "inactive") this.recorder.stop();
    this.release();
    this.done.catch(() => undefined);
  }

  private release(): void {
    window.clearTimeout(this.timer);
    this.stream.getTracks().forEach((t) => t.stop());
  }
}
