class IntakeAudio extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.includeOverlap = options.processorOptions?.includeOverlap;
    this.samples = new Float32Array(Math.ceil(sampleRate * 7.5));
    this.noise = 0.000002;
    this.reset();
    this.port.onmessage = () => {
      this.finished = true;
      this.emit();
      this.port.postMessage("flushed");
    };
  }

  reset() {
    this.length = 0;
    this.speech = 0;
    this.silence = 0;
    this.overlap = false;
  }

  emit(carry = false) {
    let tail = 0;
    if (this.speech >= sampleRate * 0.08) {
      const bytes = new ArrayBuffer(44 + this.length * 2);
      const wav = new DataView(bytes);
      wav.setUint32(0, 0x52494646);
      wav.setUint32(4, bytes.byteLength - 8, true);
      wav.setUint32(8, 0x57415645);
      wav.setUint32(12, 0x666d7420);
      wav.setUint32(16, 16, true);
      wav.setUint16(20, 1, true);
      wav.setUint16(22, 1, true);
      wav.setUint32(24, sampleRate, true);
      wav.setUint32(28, sampleRate * 2, true);
      wav.setUint16(32, 2, true);
      wav.setUint16(34, 16, true);
      wav.setUint32(36, 0x64617461);
      wav.setUint32(40, this.length * 2, true);
      const peak = this.samples.subarray(0, this.length).reduce((level, sample) => Math.max(level, Math.abs(sample)), 0);
      const gain = peak > 0.004 && peak < 0.25 ? Math.min(5, 0.25 / peak) : 1;
      for (let i = 0; i < this.length; i++) {
        const sample = Math.max(-1, Math.min(this.samples[i] * gain, 1));
        wav.setInt16(44 + i * 2, sample * 32767, true);
      }
      this.port.postMessage(this.includeOverlap ? { bytes, overlap: this.overlap } : bytes, [bytes]);
      if (carry && this.silence < sampleRate * 0.18) {
        tail = Math.floor(sampleRate * 0.42);
        this.samples.copyWithin(0, this.length - tail, this.length);
      }
    }
    this.reset();
    this.length = tail;
    this.overlap = tail > 0;
  }

  process(inputs, outputs) {
    const samples = inputs[0]?.[0];
    if (this.finished) return true;
    const count = outputs[0][0].length;
    if (!samples && !this.speech) return true;
    if (this.length + count > this.samples.length) this.emit(true);
    if (samples) {
      this.samples.set(samples, this.length);
    } else {
      this.samples.fill(0, this.length, this.length + count);
    }
    this.length += count;
    const power = samples?.reduce((total, sample) => total + sample * sample, 0) / count;
    const threshold = Math.min(0.000025, Math.max(0.0000015, this.noise * 4));
    if (power >= threshold) {
      this.speech += count;
      this.silence = 0;
    } else {
      if (Number.isFinite(power)) this.noise = this.noise * 0.97 + power * 0.03;
      this.silence += count;
    }
    if (this.speech && this.silence >= sampleRate * 0.9 && this.length >= sampleRate * 1.2) {
      this.emit();
    } else if (!this.speech && this.length >= sampleRate * 0.55) {
      const keep = Math.floor(sampleRate * 0.28);
      this.samples.copyWithin(0, this.length - keep, this.length);
      this.length = keep;
      this.overlap = false;
    }
    return true;
  }
}

registerProcessor("judicex-intake-audio", IntakeAudio);
