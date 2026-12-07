class IntakeAudio extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.includeOverlap = options.processorOptions?.includeOverlap;
    this.streaming = options.processorOptions?.streaming;
    this.samples = new Float32Array(Math.ceil(sampleRate * (this.streaming ? 0.24 : 3.2)));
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
    if (this.streaming ? this.length >= 3 : this.speech >= sampleRate * 0.08) {
      // Reduce caption upload bandwidth when the microphone runs at 44.1 or 48 kHz.
      const stride = Math.max(1, Math.floor(sampleRate / 16000));
      const rate = Math.round(sampleRate / stride);
      const frames = Math.floor(this.length / stride);
      const bytes = new ArrayBuffer(44 + frames * 2);
      const wav = new DataView(bytes);
      wav.setUint32(0, 0x52494646);
      wav.setUint32(4, bytes.byteLength - 8, true);
      wav.setUint32(8, 0x57415645);
      wav.setUint32(12, 0x666d7420);
      wav.setUint32(16, 16, true);
      wav.setUint16(20, 1, true);
      wav.setUint16(22, 1, true);
      wav.setUint32(24, rate, true);
      wav.setUint32(28, rate * 2, true);
      wav.setUint16(32, 2, true);
      wav.setUint16(34, 16, true);
      wav.setUint32(36, 0x64617461);
      wav.setUint32(40, frames * 2, true);
      const peak = this.samples.subarray(0, this.length).reduce((level, sample) => Math.max(level, Math.abs(sample)), 0);
      const gain = !this.streaming && peak > 0.004 && peak < 0.25 ? Math.min(5, 0.25 / peak) : 1;
      for (let i = 0; i < frames; i++) {
        let sum = 0;
        for (let offset = 0; offset < stride; offset++) sum += this.samples[i * stride + offset];
        const sample = Math.max(-1, Math.min(sum / stride * gain, 1));
        wav.setInt16(44 + i * 2, sample * 32767, true);
      }
      this.port.postMessage(this.includeOverlap ? { bytes, overlap: this.overlap } : bytes, [bytes]);
      if (!this.streaming && carry && this.silence < sampleRate * 0.18) {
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
    if (!samples && !this.speech && !this.streaming) return true;
    if (this.length + count > this.samples.length) this.emit(true);
    if (samples) {
      this.samples.set(samples, this.length);
    } else {
      this.samples.fill(0, this.length, this.length + count);
    }
    this.length += count;
    if (this.streaming) return true;
    const power = samples?.reduce((total, sample) => total + sample * sample, 0) / count;
    const threshold = Math.min(0.000025, Math.max(0.0000015, this.noise * 4));
    if (power >= threshold) {
      this.speech += count;
      this.silence = 0;
    } else {
      if (Number.isFinite(power)) this.noise = this.noise * 0.97 + power * 0.03;
      this.silence += count;
    }
    if (this.speech && this.silence >= sampleRate * 0.4 && this.length >= sampleRate * 0.7) {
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
