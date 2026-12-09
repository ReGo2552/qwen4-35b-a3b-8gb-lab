/**
 * Цифровая модуляция: BPSK/QPSK/16-QAM, AWGN (Бокс–Мюллер),
 * теоретическая и эмпирическая BER, предел Шеннона–Хартли.
 */

/** Типы модуляции и число бит на символ. */
export type ModulationKind = "bpsk" | "qpsk" | "qam16";

export interface ModulationSpec {
  readonly id: ModulationKind;
  readonly label: string;
  readonly bitsPerSymbol: number;
  readonly constellation: number;
}

export const MODULATIONS: Record<ModulationKind, ModulationSpec> = {
  bpsk: { id: "bpsk", label: "BPSK", bitsPerSymbol: 1, constellation: 2 },
  qpsk: { id: "qpsk", label: "QPSK", bitsPerSymbol: 2, constellation: 4 },
  qam16: { id: "qam16", label: "16-QAM", bitsPerSymbol: 4, constellation: 16 },
};

/**
 * Точки созвездия с нормированной средней энергией E_s = 1.
 * BPSK: +/-1; QPSK: (+-1 +- i)/sqrt(2); 16-QAM: сетка +-1,+-3, нормировка.
 */
export function constellationPoints(kind: ModulationKind): { i: number; q: number }[] {
  if (kind === "bpsk") {
    return [{ i: -1, q: 0 }, { i: 1, q: 0 }];
  }
  if (kind === "qpsk") {
    const s = 1 / Math.SQRT2;
    return [
      { i: -s, q: -s },
      { i: s, q: -s },
      { i: -s, q: s },
      { i: s, q: s },
    ];
  }
  const norm = 1 / Math.sqrt(10);
  const levels = [-3, -1, 1, 3].map((l) => l * norm);
  const pts: { i: number; q: number }[] = [];
  for (const i of levels) for (const q of levels) pts.push({ i, q });
  return pts;
}

/** Индекс созвездия по блоку битов (Грея для QPSK/16-QAM). */
export function bitsToSymbolIndex(kind: ModulationKind, bits: boolean[]): number {
  const n = MODULATIONS[kind].bitsPerSymbol;
  if (bits.length !== n) return 0;
  let idx = 0;
  for (const b of bits) idx = idx * 2 + (b ? 1 : 0);
  return idx;
}

/** Порядок Gray: 0->0, 1->1, 2->3, 3->2 ... */
function grayOrder(n: number): number {
  return n ^ (n >> 1);
}

/** Отображение битов в индекс созвездия с учётом Gray-кода. */
export function bitsToGraySymbolIndex(kind: ModulationKind, bits: boolean[]): number {
  const n = MODULATIONS[kind].bitsPerSymbol;
  if (bits.length !== n) return 0;
  let idx = 0;
  for (const b of bits) idx = idx * 2 + (b ? 1 : 0);
  return grayOrder(idx);
}

/** Генератор равномерных псевдослучайных чисел в (0; 1] (xorshift32). */
export function makeUniformRng(seed: number): () => number {
  let s = (seed >>> 0) || 0x9e3779b9;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    s >>>= 0;
    return (s + 1) / 4294967297;
  };
}

/**
 * Пара стандартных нормальных чисел по Боксу–Мюллеру.
 * Защита от u1 = 0: у1 >= 1e-12.
 */
export function boxMuller(u1: number, u2: number): { g1: number; g2: number } {
  const safeU1 = Math.max(Math.abs(u1), 1e-12);
  const r = Math.sqrt(-2 * Math.log(safeU1));
  return {
    g1: r * Math.cos(2 * Math.PI * u2),
    g2: r * Math.sin(2 * Math.PI * u2),
  };
}

/**
 * Приём символов через AWGN-канал: SNR в дБ -> sigma шума
 * при E_s = 1: sigma = sqrt(1 / (2 * SNR_linear)).
 */
export function awgnReceive(
  kind: ModulationKind,
  symbols: number[],
  snrDb: number,
  rng: () => number,
): { rxI: number[]; rxQ: number[] } {
  const pts = constellationPoints(kind);
  const snrLin = Math.pow(10, snrDb / 10);
  const sigma = snrLin > 0 ? Math.sqrt(1 / (2 * snrLin)) : Infinity;
  const rxI: number[] = [];
  const rxQ: number[] = [];
  for (const symIdx of symbols) {
    const p = pts[symIdx % pts.length] ?? { i: 0, q: 0 };
    const n1 = boxMuller(rng(), rng());
    const n2 = boxMuller(rng(), rng());
    rxI.push(p.i + (Number.isFinite(sigma) ? sigma * n1.g1 : 0));
    rxQ.push(p.q + (Number.isFinite(sigma) ? sigma * n2.g2 : 0));
  }
  return { rxI, rxQ };
}

/** Решение по принципу ближайшего соседа для массива приёмных точек. */
export function decideSymbols(
  kind: ModulationKind,
  rxI: number[],
  rxQ: number[],
): number[] {
  const pts = constellationPoints(kind);
  return rxI.map((i, n) => {
    const q = rxQ[n] ?? 0;
    let best = 0;
    let bestD = Infinity;
    for (let k = 0; k < pts.length; k++) {
      const di = pts[k]!.i - i;
      const dq = pts[k]!.q - q;
      const d = di * di + dq * dq;
      if (d < bestD) {
        bestD = d;
        best = k;
      }
    }
    return best;
  });
}

/** Эмпирическая BER по переданным и принятым индексам символов.
 * Считаются именно битовые ошибки: индексы переводятся в метки Грея,
 * число расставленных бит делится на общее число бит пакета. */
export function empiricalBer(
  kind: ModulationKind,
  txSymbols: number[],
  rxSymbols: number[],
): number {
  const k = MODULATIONS[kind].bitsPerSymbol;
  if (txSymbols.length === 0) return 0;
  let bitErrs = 0;
  for (let n = 0; n < txSymbols.length; n++) {
    let diff = grayOrder(txSymbols[n]!) ^ grayOrder(rxSymbols[n]!);
    while (diff > 0) {
      bitErrs += diff & 1;
      diff >>= 1;
    }
  }
  return bitErrs / (txSymbols.length * k);
}

/** Функция ошибки дополнения erfc (аппроксимация, |eps| < 1e-7). */
export function erfc(x: number): number {
  const z = Math.abs(x);
  const t = 1 / (1 + z / 2);
  const r =
    t *
    Math.exp(
      -z * z -
        1.26551223 +
        t *
          (1.00002368 +
            t *
              (0.37409196 +
                t *
                  (0.09678418 +
                    t *
                      (-0.18628806 +
                        t *
                          (0.27886807 +
                            t *
                              (-1.13520398 +
                                t *
                                  (1.48851587 +
                                    t *
                                      (-0.82215223 + t * 0.17087277)))))))),
    );
  return x >= 0 ? r : 2 - r;
}

/** Функция хвоста Q(x) = 0.5·erfc(x/√2). */
function q(x: number): number {
  return 0.5 * erfc(x / Math.SQRT2);
}

/**
 * Теоретическая BER. SNR трактуется как Es/N0 — та же единица,
 * что использует awgnReceive (E_s = 1), поэтому теория и эмпирика
 * сравниваются напрямую.
 * BPSK: Q(√(2Eb/N0)), Eb = Es;
 * QPSK: Q(√(2Eb/N0)), Eb = Es/2;
 * 16-QAM: Pb ≈ (4/k)(1 − 1/√M)·Q(√(3k/(M−1)·Eb/N0)), Eb = Es/4, k = 4, M = 16.
 */
export function theoreticalBer(kind: ModulationKind, snrDb: number): number {
  const esno = Math.pow(10, snrDb / 10);
  if (!Number.isFinite(esno) || esno <= 0) return 0.5;
  if (kind === "qam16") {
    // Eb/N0 = Es/(4N0): аргумент Q(√(12/15 · Es/(4N0))) = Q(√(Es/(5N0)))
    return clampProb(0.75 * q(Math.sqrt(esno / 5)));
  }
  const k = MODULATIONS[kind].bitsPerSymbol;
  return clampProb(q(Math.sqrt((2 * esno) / k)));
}

function clampProb(p: number): number {
  if (!Number.isFinite(p)) return 0.5;
  return Math.min(1, Math.max(0, p));
}

/** Предел Шеннона: C = B * log2(1 + SNR_linear), бит/с. */
export function shannonCapacity(bandwidthHz: number, snrDb: number): number {
  if (!(bandwidthHz > 0)) return 0;
  const snrLin = Math.pow(10, snrDb / 10);
  if (!Number.isFinite(snrLin) || snrLin < 0) return 0;
  return bandwidthHz * Math.log2(1 + snrLin);
}

/** Спектральная эффективность, бит/с/Гц. */
export function spectralEfficiency(kind: ModulationKind): number {
  return MODULATIONS[kind].bitsPerSymbol;
}

/** Битовая скорость, бит/с: R = B * bitsPerSymbol (при кодировании без избыточности). */
export function bitRate(bandwidthHz: number, kind: ModulationKind): number {
  return bandwidthHz * MODULATIONS[kind].bitsPerSymbol;
}