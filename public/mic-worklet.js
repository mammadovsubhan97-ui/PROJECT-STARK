class JarvisMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.pending = [];
    this.pendingFrames = 0;
    this.batchFrames = Math.round(sampleRate * 0.02);
  }

  process(inputs, outputs) {
    const outputChannels = outputs[0] || [];
    for (const channel of outputChannels) {
      channel.fill(0);
    }
    const channels = inputs[0];
    if (!channels || channels.length === 0 || !channels[0]) {
      return true;
    }
    const frames = channels[0].length;
    const mono = new Float32Array(frames);
    for (let i = 0; i < frames; i += 1) {
      let sum = 0;
      for (let channel = 0; channel < channels.length; channel += 1) {
        sum += channels[channel][i] || 0;
      }
      mono[i] = sum / channels.length;
    }
    this.pending.push(mono);
    this.pendingFrames += frames;
    if (this.pendingFrames >= this.batchFrames) {
      const merged = new Float32Array(this.pendingFrames);
      let offset = 0;
      for (const part of this.pending) {
        merged.set(part, offset);
        offset += part.length;
      }
      this.port.postMessage({ samples: merged, sampleRate }, [merged.buffer]);
      this.pending = [];
      this.pendingFrames = 0;
    }
    return true;
  }
}

registerProcessor('jarvis-mic', JarvisMicProcessor);
