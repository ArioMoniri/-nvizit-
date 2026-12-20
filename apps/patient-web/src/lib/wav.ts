import { toPcm16 } from "@/hooks/audioLevel";

/**
 * 16 kHz mono 16-bit PCM WAV, the format the pod's research read-aloud keeps (RB-37, onprem-v1 section
 * 4.3). The recorder hands over mono float samples at the microphone's rate; they go through the same
 * 16 kHz PCM conversion the live speech path uses (`toPcm16`) and get a WAV header.
 */
export const WAV_RATE = 16000;

/** A WAV file around little-endian 16-bit mono PCM at `rate` Hz. */
export function wavFile(pcm16: ArrayBuffer, rate: number = WAV_RATE): ArrayBuffer {
  const out = new ArrayBuffer(44 + pcm16.byteLength);
  const v = new DataView(out);
  const text = (at: number, s: string) => {
    for (let i = 0; i < s.length; i++) v.setUint8(at + i, s.charCodeAt(i));
  };
  text(0, "RIFF");
  v.setUint32(4, 36 + pcm16.byteLength, true);
  text(8, "WAVE");
  text(12, "fmt ");
  v.setUint32(16, 16, true); // PCM header size
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true); // bytes per second
  v.setUint16(32, 2, true); // block align
  v.setUint16(34, 16, true); // bits per sample
  text(36, "data");
  v.setUint32(40, pcm16.byteLength, true);
  new Uint8Array(out, 44).set(new Uint8Array(pcm16));
  return out;
}

/** Mono float samples recorded at `rate` Hz → one 16 kHz mono WAV blob. */
export function wavBlob(samples: Float32Array, rate: number): Blob {
  return new Blob([wavFile(toPcm16(samples, rate))], { type: "audio/wav" });
}
