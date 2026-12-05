class IntakeAudio extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = new Float32Array(Math.ceil(sampleRate * 6));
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
  }

  emit() {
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
      for (let i = 0; i < this.length; i++) {
        const sample = Math.max(-1, Math.min(this.samples[i], 1));
        wav.setInt16(44 + i * 2, sample * 32767, true);
      }
      this.port.postMessage(bytes, [bytes]);
    }
    this.reset();
  }

  process(inputs, outputs) {
    const samples = inputs[0]?.[0];
    if (this.finished) return true;
    const count = outputs[0][0].length;
    if (!samples && !this.speech) return true;
    if (this.length + count > this.samples.length) this.emit();
    if (samples) {
      this.samples.set(samples, this.length);
    } else {
      this.samples.fill(0, this.length, this.length + count);
    }
    this.length += count;
    const power = samples?.reduce((total, sample) => total + sample * sample, 0) / count;
    if (power >= 0.000025) {
      this.speech += count;
      this.silence = 0;
    } else {
      this.silence += count;
    }
    if (this.speech && this.silence >= sampleRate * 0.65 && this.length >= sampleRate * 1.2) {
      this.emit();
    } else if (!this.speech && this.length >= sampleRate * 0.4) {
      const keep = Math.floor(sampleRate * 0.2);
      this.samples.copyWithin(0, this.length - keep, this.length);
      this.length = keep;
    }
    return true;
  }
}

registerProcessor("judicex-intake-audio", IntakeAudio);
