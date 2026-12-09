import { useMemo, useState } from "react";
import { ModuleTabs, Telemetry, PresetBar, Formula } from "../components/Panel";
import { Slider, SelectRow } from "../components/Slider";
import {
  MODULATIONS,
  type ModulationKind,
  awgnReceive,
  decideSymbols,
  empiricalBer,
  makeUniformRng,
  shannonCapacity,
  bitRate,
  spectralEfficiency,
  theoreticalBer,
} from "../physics/modulation";
import { fmt, fmtSci } from "../canvas/draw";
import { WaveformCanvas } from "./modulation/WaveformCanvas";
import { ConstellationCanvas } from "./modulation/ConstellationCanvas";

interface ModemState {
  kind: ModulationKind;
  bandwidthMhz: number;
  snrDb: number;
  seed: number;
}

const PRESETS: { id: string; label: string; value: Omit<ModemState, "seed"> }[] = [
  { id: "lora-like", label: "Robust: BPSK · 0.5 МГц · 5 дБ", value: { kind: "bpsk", bandwidthMhz: 0.5, snrDb: 5 } },
  { id: "wifi24", label: "Wi-Fi: QPSK · 20 МГц · 25 дБ", value: { kind: "qpsk", bandwidthMhz: 20, snrDb: 25 } },
  { id: "lte", label: "LTE: 16-QAM · 20 МГц · 20 дБ", value: { kind: "qam16", bandwidthMhz: 20, snrDb: 20 } },
  { id: "edge", label: "Граница связи: 16-QAM · 5 МГц · 8 дБ", value: { kind: "qam16", bandwidthMhz: 5, snrDb: 8 } },
];

const SYMBOL_COUNT = 2000;

export function ModulationModule() {
  const [st, setSt] = useState<ModemState>({ kind: "qpsk", bandwidthMhz: 20, snrDb: 20, seed: 42 });

  const result = useMemo(() => {
    const rng = makeUniformRng(st.seed);
    const nBits = MODULATIONS[st.kind].bitsPerSymbol;
    const tx: number[] = [];
    for (let s = 0; s < SYMBOL_COUNT; s++) {
      const bits: boolean[] = [];
      for (let b = 0; b < nBits; b++) bits.push(rng() > 0.5);
      let idx = 0;
      for (const bit of bits) idx = idx * 2 + (bit ? 1 : 0);
      tx.push(idx);
    }
    const { rxI, rxQ } = awgnReceive(st.kind, tx, st.snrDb, rng);
    const rx = decideSymbols(st.kind, rxI, rxQ);
    return { tx, rxI, rxQ, berEmp: empiricalBer(st.kind, tx, rx) };
  }, [st.kind, st.snrDb, st.seed]);

  const berTheo = theoreticalBer(st.kind, st.snrDb);
  const capacityMbps = shannonCapacity(st.bandwidthMhz * 1e6, st.snrDb) / 1e6;
  const rateMbps = bitRate(st.bandwidthMhz * 1e6, st.kind) / 1e6;

  const set = (patch: Partial<ModemState>) => setSt((s) => ({ ...s, ...patch }));
  const activePreset = PRESETS.find(
    (p) => p.value.kind === st.kind && p.value.bandwidthMhz === st.bandwidthMhz && p.value.snrDb === st.snrDb,
  )?.id;

  const telemetry = [
    { label: "BER теоретический", value: berTheo < 1e-9 ? "< 1e-9" : fmtSci(berTheo, 2), tone: berTheo < 1e-4 ? ("ok" as const) : berTheo < 1e-2 ? ("warn" as const) : ("bad" as const) },
    { label: "BER эмпирический", value: result.berEmp === 0 ? "0 (пакет чист)" : fmtSci(result.berEmp, 2), tone: result.berEmp < 1e-4 ? ("ok" as const) : result.berEmp < 1e-2 ? ("warn" as const) : ("bad" as const) },
    { label: "Бит на символ", value: `${MODULATIONS[st.kind].bitsPerSymbol}` },
    { label: "Спектр. эффективность", value: `${fmt(spectralEfficiency(st.kind), 0)} бит/с/Гц` },
    { label: "Скорость R = B·k", value: `${fmt(rateMbps, 2)} Мбит/с` },
    { label: "Предел Шеннона C", value: `${fmt(capacityMbps, 2)} Мбит/с`, tone: rateMbps <= capacityMbps ? ("ok" as const) : ("bad" as const) },
    { label: "Использование ёмкости", value: `${fmt(Math.min(999, (rateMbps / Math.max(capacityMbps, 1e-9)) * 100), 1)} %` },
  ];

  const lab = (
    <div className="lab-layout">
      <div>
        <div className="panel">
          <h3>Параметры канала</h3>
          <SelectRow
            label="Модуляция"
            value={st.kind}
            options={(Object.keys(MODULATIONS) as ModulationKind[]).map((k) => ({
              value: k,
              label: MODULATIONS[k]!.label,
            }))}
            onChange={(kind) => set({ kind })}
          />
          <Slider label="Ширина полосы B" value={st.bandwidthMhz} min={0.5} max={40} step={0.5} unit="МГц" onChange={(bandwidthMhz) => set({ bandwidthMhz })} />
          <Slider label="SNR" value={st.snrDb} min={-5} max={40} step={0.5} unit="дБ" onChange={(snrDb) => set({ snrDb })} />
          <div className="preset-bar">
            <button type="button" className="btn" onClick={() => set({ seed: st.seed + 1 })}>
              Новый пакет символов
            </button>
          </div>
          <PresetBar
            presets={PRESETS}
            active={activePreset}
            onPick={(v) => set({ ...v, seed: st.seed })}
          />
        </div>
        <div className="panel">
          <Telemetry rows={telemetry} />
          <p className="mission-hint" style={{ marginTop: 8 }}>
            Эмпирический BER измерен по пакету из {SYMBOL_COUNT.toLocaleString("ru-RU")} символов
            с шумом AWGN (генератор Бокса–Мюллера, детектор ближайшего соседа).
          </p>
        </div>
      </div>
      <div className="canvas-stack">
        <WaveformCanvas rxI={result.rxI} rxQ={result.rxQ} />
        <ConstellationCanvas rxI={result.rxI} rxQ={result.rxQ} txSymbols={result.tx} kind={st.kind} />
      </div>
    </div>
  );

  const theory = (
    <div className="theory-panel">
      <h3>Как цифры превращаются в волны</h3>
      <p>
        Модуляция — это способ «посадить» биты в амплитуду и фазу несущей.
        BPSK использует две фазы (1 бит на символ), QPSK — четыре (2 бита),
        комбинация амплитуды в 16-QAM и фазы — 16 точек, по 4 бита на символ. Все
        созвездия нормированы так, чтобы средняя энергия символа была равна 1.
      </p>
      <h3>Шум и ошибка символа</h3>
      <p>
        Реальный канал добавляет случайные помехи — аддитивный белый гауссовский
        шум (AWGN). В симуляторе пары нормальных чисел генерируются
        преобразованием Бокса–Мюллера. Точка на карте I/Q «плывёт»; если её унесло
        через границу между зонами ответственности — детектор ошибся.
      </p>
      <Formula
        expr="C = B · log₂(1 + SNR)"
        vars={[
          { sym: "C", text: "пропускная способность канала, бит/с" },
          { sym: "B", text: "ширина полосы, Гц" },
          { sym: "SNR", text: "отношение сигнал/шум в линейных единицах: 10^(SNR_дБ/10)" },
        ]}
      />
      <h3>Верхняя планка Шеннона</h3>
      <p>
        Формула Шеннона–Хартли — это физический потолок: никакая модуляция,
        кодирование или хитрость не дадут надёжной связи быстрее C при данной
        полосе и SNR. Отрицательный SNR в дБ не страшен: SNR_linear просто
        меньше единицы, и ёмкость стремится к нулю, но не отрицательна.
      </p>
      <h3>BER: теория против эксперимента</h3>
      <p>
        Теоретическая BER для BPSK/QPSK равна Q(√(2E_b/N₀)), для 16-QAM — с
        поправкой на геометрию решётки; SNR в обеих формулах трактуется одинаково
        (E_s/N₀), поэтому теория и эксперимент сравниваются напрямую.
        Эмпирический BER считает именно битовые ошибки: принятый символ
        декодируется Грея-кодом и сравнивается с переданным по bit-бит.
        При конечном пакете ошибок статистика «дрожит» вокруг теории — это
        разброс выборки, а не баг.
      </p>
    </div>
  );

  return <ModuleTabs theory={theory} lab={lab} />;
}