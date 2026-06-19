class AudioStreamProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.bufferSize = 4096
    this.buffer = new Float32Array(this.bufferSize)
    this.bufferIndex = 0
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0]
    if (input && input[0]) {
      const audioData = input[0]
      for (let i = 0; i < audioData.length; i++) {
        this.buffer[this.bufferIndex++] = audioData[i]
        if (this.bufferIndex >= this.bufferSize) {
          this.port.postMessage(this.buffer)
          this.buffer = new Float32Array(this.bufferSize)
          this.bufferIndex = 0
        }
      }
    }
    return true
  }
}

registerProcessor('audio-stream-processor', AudioStreamProcessor)

