import { request } from "./api";
import { append, remember, parts, type Draft } from "./drafts";

export interface LiveOptions {
  provider: "local" | "cloud" | "automatic";
  model: "tiny" | "base";
  language: string | null;
  live_consent: boolean;
  participant_permission: boolean;
}
export interface LiveEvent {
  type: string;
  message?: string;
  text?: string;
  provider?: string;
  model?: string;
  captured_ms?: number;
  level?: number;
  event_id?: number;
  next_seq?: number;
  session_id?: string;
}
export class Microphone {
  readonly draft: Draft;
  private recorder: MediaRecorder;
  private ctx?: AudioContext;
  private node?: AudioWorkletNode;
  private levelTimer?: number;
  private socket?: WebSocket;
  private writes: Promise<void> = Promise.resolve();
  private emergency: Blob[] = [];
  private writeFailed = false;
  private seq = 0;
  private samples = 0;
  private ack = 0;
  private lastEvent = 0;
  private closing = false;
  private started = false;
  private finished: Promise<void>;
  private interrupted = false;

  constructor(
    private stream: MediaStream,
    private emit: (e: LiveEvent) => void,
    interrupted: () => void,
  ) {
    const mime = [
      "audio/webm;codecs=opus",
      "audio/ogg;codecs=opus",
      "audio/mp4",
    ].find((m) => MediaRecorder.isTypeSupported(m));
    if (!mime)
      throw new Error(
        "This browser has no supported microphone recording format.",
      );
    this.recorder = new MediaRecorder(stream, { mimeType: mime });
    this.draft = { id: crypto.randomUUID(), mime, created: Date.now() };
    let index = 0;
    this.recorder.ondataavailable = ({ data }) => {
      if (!data.size) return;
      const i = index++;
      this.writes = this.writes.then(async () => {
        if (!this.writeFailed) {
          try {
            await append(this.draft.id, i, data);
            return;
          } catch {
            this.writeFailed = true;
            this.emit({
              type: "warning",
              message:
                "Browser storage is full. Save before leaving this page.",
            });
          }
        }
        this.emergency.push(data);
      });
    };
    this.finished = new Promise((resolve) => {
      this.recorder.onstop = () => resolve();
    });
    const loss = () => {
      if (!this.closing && !this.interrupted) {
        this.interrupted = true;
        interrupted();
      }
    };
    stream.getAudioTracks()[0].onended = loss;
    this.recorder.onerror = loss;
  }
  async start(options: LiveOptions) {
    await remember(this.draft);
    if (this.closing) return;
    this.recorder.start(500);
    this.started = true;
    try {
      const ctx = (this.ctx = new AudioContext({ sampleRate: 16000 }));
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      ctx.createMediaStreamSource(this.stream).connect(analyser);
      const values = new Float32Array(analyser.fftSize);
      this.levelTimer = window.setInterval(() => {
        analyser.getFloatTimeDomainData(values);
        const peak =
          this.recorder.state === "recording"
            ? values.reduce((v, x) => Math.max(v, Math.abs(x)), 0)
            : 0;
        this.emit({ type: "level", level: peak });
      }, 100);
      await ctx.resume();
    } catch {
      this.emit({
        type: "warning",
        message: "Audio analysis is unavailable. Recording locally.",
      });
      return;
    }
    void this.captions(options).catch(() => {
      this.socket?.close();
      if (!this.closing)
        this.emit({
          type: "error",
          message:
            "Captions unavailable. Microphone audio is still being saved locally.",
        });
    });
  }
  private async captions(options: LiveOptions) {
    const session = await request<{ session_id: string; frame_ms: number }>(
      "/live",
      "POST",
      options,
    );
    if (this.closing) return;
    this.draft.session = session.session_id;
    await remember(this.draft);
    if (this.closing) return;
    const ctx = this.ctx!;
    if (ctx.sampleRate !== 16000) throw new Error("Unsupported capture rate.");
    await ctx.audioWorklet.addModule("/pcm-worklet.js");
    if (this.closing) return;
    const node = (this.node = new AudioWorkletNode(ctx, "meetintel-pcm", {
      channelCount: 1,
      channelCountMode: "explicit",
      processorOptions: { frameSamples: session.frame_ms * 16 },
    }));
    ctx.createMediaStreamSource(this.stream).connect(node);
    const mute = ctx.createGain();
    mute.gain.value = 0;
    node.connect(mute).connect(ctx.destination);
    const ws = (this.socket = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/live/" +
        session.session_id,
    ));
    let ready = false,
      ended = false,
      delayed = false;
    ws.onmessage = ({ data }) => {
      const e = JSON.parse(data) as LiveEvent;
      if (
        e.session_id !== session.session_id ||
        !e.event_id ||
        e.event_id <= this.lastEvent
      )
        return;
      this.lastEvent = e.event_id;
      if (e.type === "ack") {
        this.ack = e.next_seq || 0;
        return;
      }
      if (e.type === "connected") ready = true;
      if (e.type === "error" || e.type === "end") ended = true;
      this.emit(e);
      if (e.type === "end") ws.close();
    };
    ws.onclose = () => {
      if (!ended && !this.closing)
        this.emit({
          type: "error",
          message: "Caption connection closed. Local recording continues.",
        });
    };
    // Start sending as soon as the handshake completes, including model warm-up.
    ws.onopen = () => {
      ready = true;
      if (this.recorder.state === "paused") node.port.postMessage("pause");
    };
    node.port.onmessage = ({ data }) => {
      if (data.control) {
        if (ready && ws.readyState === 1)
          ws.send(JSON.stringify({ type: data.control }));
        return;
      }

      if (!ready || ws.readyState !== 1 || ended) return;
      const backlog = this.seq - this.ack;
      if (backlog > 120 || ws.bufferedAmount > 512000) {
        ended = true;
        ws.close();
        this.emit({
          type: "error",
          message:
            "Caption buffer filled. Recording continues. Run final transcription after saving.",
        });
        return;
      }
      if (backlog > 30 && !delayed) {
        delayed = true;
        this.emit({ type: "status", message: "Captions delayed" });
      }
      if (backlog < 5 && delayed) {
        delayed = false;
        this.emit({ type: "status", message: "Capturing" });
      }
      const pcm = data.pcm as Int16Array,
        frame = new ArrayBuffer(16 + pcm.byteLength),
        header = new DataView(frame);
      header.setUint32(0, this.seq++, true);
      header.setUint32(4, this.samples, true);
      header.setFloat64(8, performance.now(), true);
      this.samples += pcm.length;
      new Uint8Array(frame, 16).set(new Uint8Array(pcm.buffer));
      ws.send(frame);
    };

    await ctx.resume();
  }
  pause() {
    this.recorder.pause();
    this.node?.port.postMessage("pause");
  }
  resume() {
    this.recorder.resume();
    this.node?.port.postMessage("resume");
  }
  async stop() {
    this.closing = true;
    window.clearInterval(this.levelTimer);
    if (this.recorder.state !== "inactive") this.recorder.stop();
    // A disconnected device can set inactive before its last dataavailable event.
    if (this.started) await this.finished;
    this.stream.getTracks().forEach((t) => t.stop());
    if (
      this.node &&
      this.socket?.readyState === 1 &&
      this.ctx?.state === "running"
    ) {
      const ws = this.socket;
      this.node.port.postMessage("end");
      await new Promise<void>((resolve) => {
        const timer = setTimeout(() => {
          ws.close();
          resolve();
        }, 6000);
        ws.addEventListener(
          "close",
          () => {
            clearTimeout(timer);
            resolve();
          },
          { once: true },
        );
      });
    } else this.socket?.close();
    this.node?.disconnect();
    if (this.ctx && this.ctx.state !== "closed") await this.ctx.close();
    await this.writes;
    return new Blob([...(await parts(this.draft.id)), ...this.emergency], {
      type: this.draft.mime,
    });
  }
}
