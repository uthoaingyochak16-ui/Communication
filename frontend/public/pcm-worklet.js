// The sound of a call → 100 ms pieces of 16 kHz PCM16 (utils/liveText.js). A file of its own: the page's CSP allows
// no blob: / data: scripts.
class Pcm16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.piece = new Int16Array(1600);
    this.filled = 0;
    this.sum = 0;
    this.count = 0;
    this.pos = 0;
  }

  process(inputs) {
    for (const sample of inputs[0]?.[0] || []) {
      this.sum += sample;
      this.count += 1;
      this.pos += 1;
      if (this.pos < this.step) continue;
      const value = Math.max(-1, Math.min(1, this.sum / this.count)) * 32767;
      this.sum = 0;
      this.count = 0;
      while (this.pos >= this.step) {
        this.pos -= this.step;
        this.piece[this.filled] = value;
        this.filled += 1;
        if (this.filled === this.piece.length) {
          this.port.postMessage(this.piece.buffer, [this.piece.buffer]);
          this.piece = new Int16Array(1600);
          this.filled = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("pcm16k", Pcm16k);
