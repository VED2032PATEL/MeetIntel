// AudioContext resamples the source to 16 kHz before this mono processor.
class FrameProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.size = options.processorOptions.frameSamples;
    this.buffer = new Int16Array(this.size);
    this.used = 0;
    this.peak = 0;
    this.enabled = true;
    this.port.onmessage = ({ data }) => {
      if (data !== "resume") this.flush();
      this.enabled = data === "resume";
      this.port.postMessage({ control: data });
    };
  }
  flush() {
    if (!this.used) return;
    const pcm = this.buffer.slice(0, this.used);
    this.port.postMessage({ pcm, level: this.peak }, [pcm.buffer]);
    this.used = 0;
    this.peak = 0;
  }
  process(inputs) {
    if (this.enabled)
      for (const value of inputs[0]?.[0] || []) {
        const v = Math.min(1, Math.max(-1, value));
        this.buffer[this.used++] = Math.round(v < 0 ? v * 32768 : v * 32767);
        this.peak = Math.max(this.peak, Math.abs(v));
        if (this.used === this.size) this.flush();
      }
    return true;
  }
}
registerProcessor("meetintel-pcm", FrameProcessor);
