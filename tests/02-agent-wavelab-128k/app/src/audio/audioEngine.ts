/**
 * Аудио-движок модуля «Природа волн»: синтез синуса и анализ микрофона.
 * Безопасные ограничения: gain <= 0.12, частота 60–2000 Гц,
 * обязательное освобождение AudioContext и медиатраков.
 */

export const MAX_GAIN = 0.12;
export const AUDIO_FREQ_MIN = 60;
export const AUDIO_FREQ_MAX = 2000;

/** Частота, безопасная для динамика (для звука, не для эфира). */
export function clampAudioFreq(fHz: number): number {
  return Math.min(AUDIO_FREQ_MAX, Math.max(AUDIO_FREQ_MIN, fHz));
}

/** Менеджер тонального генератора. */
export class ToneEngine {
  private ctx: AudioContext | null = null;
  private osc: OscillatorNode | null = null;
  private gain: GainNode | null = null;
  private freqHz: number;

  constructor(freqHz: number) {
    this.freqHz = freqHz;
  }

  get running(): boolean {
    return this.ctx !== null;
  }

  async start(): Promise<void> {
    this.stop();
    const ctx = new AudioContext();
    await ctx.resume();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = clampAudioFreq(this.freqHz);
    gain.gain.value = MAX_GAIN;
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    this.ctx = ctx;
    this.osc = osc;
    this.gain = gain;
  }

  setFrequency(fHz: number): void {
    this.freqHz = fHz;
    if (this.osc) this.osc.frequency.value = clampAudioFreq(fHz);
  }

  stop(): void {
    if (this.osc) {
      try {
        this.osc.stop();
      } catch {
        // уже остановлен
      }
      this.osc.disconnect();
      this.osc = null;
    }
    this.gain?.disconnect();
    this.gain = null;
    if (this.ctx) {
      void this.ctx.close();
      this.ctx = null;
    }
  }
}

/** Результат инициализации микрофона. */
export type MicStartResult = "ok" | "denied" | "unsupported";

/** Менеджер микрофона: живая осциллограмма и FFT через AnalyserNode. */
export class MicAnalyser {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private stream: MediaStream | null = null;
  private source: MediaStreamAudioSourceNode | null = null;

  get running(): boolean {
    return this.ctx !== null;
  }

  async start(): Promise<MicStartResult> {
    this.stop();
    if (!navigator.mediaDevices?.getUserMedia || typeof AudioContext === "undefined") {
      return "unsupported";
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      return "denied";
    }
    const ctx = new AudioContext();
    await ctx.resume();
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048;
    analyser.smoothingTimeConstant = 0.75;
    source.connect(analyser);
    this.ctx = ctx;
    this.source = source;
    this.analyser = analyser;
    this.stream = stream;
    return "ok";
  }

  /** Заполняет буфер временной области (oscilloscope). */
  readTimeDomain(out: Float32Array<ArrayBuffer>): boolean {
    if (!this.analyser) return false;
    this.analyser.getFloatTimeDomainData(out);
    return true;
  }

  /** Заполняет буфер спектра (dB-масштаб, 0..-100 дБ). */
  readFrequencyDomain(out: Float32Array<ArrayBuffer>): boolean {
    if (!this.analyser) return false;
    this.analyser.getFloatFrequencyData(out);
    return true;
  }

  /** Частота бина FFT, соответствующего индексу. */
  binHz(index: number): number {
    if (!this.ctx || !this.analyser) return 0;
    return (index * this.ctx.sampleRate) / this.analyser.fftSize;
  }

  stop(): void {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.source?.disconnect();
    this.source = null;
    this.analyser?.disconnect();
    this.analyser = null;
    if (this.ctx) {
      void this.ctx.close();
      this.ctx = null;
    }
  }
}