'use strict';
/**
 * Phone reference microphone capture AudioWorklet for Stage-1 acoustic calibration.
 * Streams raw mono Int16 PCM chunks (~20ms) to main thread for WebSocket uplink.
 */
class RoomStageMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunkSamples = Math.round(sampleRate * 0.02);
    this.buf = new Int16Array(this.chunkSamples);
    this.offset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input.length) return true;
    const ch = input[0];
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.offset++] = Math.round(s * 32767);
      if (this.offset >= this.chunkSamples) {
        const copy = this.buf.slice(0);
        this.port.postMessage({ pcm: copy.buffer, sampleRate, ctxTime: currentTime }, [copy.buffer]);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('roomstage-mic', RoomStageMicProcessor);
