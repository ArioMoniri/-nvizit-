/** RMS level (0..1) of an AnalyserNode, eased for a calm waveform. */
export function readLevel(analyser: AnalyserNode, buf: Uint8Array<ArrayBuffer>): number {
  analyser.getByteTimeDomainData(buf);
  let sum = 0;
  for (let i = 0; i < buf.length; i++) {
    const v = ((buf[i] ?? 128) - 128) / 128;
    sum += v * v;
  }
  return Math.min(1, Math.sqrt(sum / buf.length) * 3);
}

/** Float32 [-1,1] at `fromRate` → PCM16 little-endian mono at 16 kHz. */
export function toPcm16(input: Float32Array, fromRate: number): ArrayBuffer {
  const ratio = fromRate / 16000;
  const outLen = Math.floor(input.length / ratio);
  const out = new DataView(new ArrayBuffer(outLen * 2));
  for (let i = 0; i < outLen; i++) {
    // Box-filter average over the source window (adequate for speech at 16 kHz).
    const start = Math.floor(i * ratio);
    const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
    let acc = 0;
    for (let j = start; j < end && j < input.length; j++) acc += input[j] ?? 0;
    const s = Math.max(-1, Math.min(1, acc / (end - start)));
    out.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return out.buffer;
}

export async function openMic(): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
}
