import { useState } from "react";
import { ModuleTabs, Telemetry, PresetBar, Formula } from "../components/Panel";
import { Slider, SelectRow } from "../components/Slider";
import { MEDIA, type MediumKind, wavelength, period, dbmToMilliwatt } from "../physics/waves";
import { SoundWaveCanvas } from "./waves/SoundWaveCanvas";
import { CircuitScopeCanvas } from "./waves/CircuitScopeCanvas";
import { EmWaveCanvas } from "./waves/EmWaveCanvas";
import { MicCanvas } from "./waves/MicCanvas";
import { useWaveAudio } from "./waves/useWaveAudio";
import { fmt, fmtSci, fmtTime, fmtLength } from "../canvas/draw";
import { clampAudioFreq } from "../audio/audioEngine";

interface WaveState {
  logF: number;
  amplitudeV: number;
  resistanceOhm: number;
  medium: MediumKind;
  timeScale: number;
}

const PRESETS: { id: string; label: string; value: WaveState }[] = [
  { id: "voice", label: "Голос 300 Гц", value: { logF: Math.log10(300), amplitudeV: 1, resistanceOhm: 100, medium: "air", timeScale: 0.004 } },
  { id: "mains", label: "Сеть 50 Гц", value: { logF: Math.log10(50), amplitudeV: 5, resistanceOhm: 220, medium: "cable", timeScale: 0.05 } },
  { id: "fm", label: "FM-радио 100 МГц", value: { logF: 8, amplitudeV: 2, resistanceOhm: 50, medium: "vacuum", timeScale: 0.00000002 } },
  { id: "wifi", label: "Wi-Fi 2.4 ГГц", value: { logF: Math.log10(2.4e9), amplitudeV: 1, resistanceOhm: 50, medium: "vacuum", timeScale: 0.000000001 } },
  { id: "wifi5", label: "Wi-Fi 5 ГГц", value: { logF: Math.log10(5e9), amplitudeV: 1, resistanceOhm: 50, medium: "vacuum", timeScale: 5e-10 } },
];

function formatFreq(logF: number): string {
  const f = Math.pow(10, logF);
  if (f >= 1e9) return `${(f / 1e9).toFixed(2)} ГГц`;
  if (f >= 1e6) return `${(f / 1e6).toFixed(1)} МГц`;
  if (f >= 1e3) return `${(f / 1e3).toFixed(2)} кГц`;
  return `${f.toFixed(0)} Гц`;
}

export function WaveModule() {
  const [st, setSt] = useState<WaveState>(PRESETS[0]!.value);
  const f = Math.pow(10, st.logF);
  const v = MEDIA[st.medium].speed;
  const lam = wavelength(f, v);
  const T = period(f);
  const iPeak = st.resistanceOhm > 0 ? st.amplitudeV / st.resistanceOhm : 0;
  const pPeak = st.resistanceOhm > 0 ? (st.amplitudeV ** 2) / st.resistanceOhm : 0;

  const { toneOn, toggleTone, micOn, toggleMic, micError, mic } = useWaveAudio(
    clampAudioFreq(f),
  );

  const set = (patch: Partial<WaveState>) => setSt((s) => ({ ...s, ...patch }));
  const activePreset = PRESETS.find(
    (p) =>
      Math.abs(p.value.logF - st.logF) < 1e-6 &&
      p.value.amplitudeV === st.amplitudeV &&
      p.value.resistanceOhm === st.resistanceOhm &&
      p.value.medium === st.medium,
  )?.id;

  const telemetry = [
    { label: "Скорость среды v", value: v >= 1e6 ? `${fmt(v / 1e6, 1)} млн м/с` : `${fmt(v, 0)} м/с` },
    { label: "Период T = 1/f", value: fmtTime(T) },
    { label: "Длина волны λ = v/f", value: fmtLength(lam) },
    { label: "Полуволновая антенна λ/2", value: fmtLength(lam / 2) },
    { label: "Четвертьволновая λ/4", value: fmtLength(lam / 4) },
    { label: "Ток I пик", value: `${fmt(iPeak * 1000, 1)} мА` },
    { label: "Мощность P пик", value: pPeak >= 1 ? `${fmt(pPeak, 2)} Вт` : `${fmt(pPeak * 1000, 1)} мВт` },
    { label: "Мощность в дБм", value: pPeak > 0 ? `${fmt(10 * Math.log10(pPeak * 1000), 1)} дБм` : "—" },
  ];

  const scaleRows = [
    { name: "Голос 300 Гц (воздух)", m: wavelength(300, 343) },
    { name: "FM-радио 100 МГц (эфир)", m: wavelength(100e6, 299792458) },
    { name: "Wi-Fi 2.4 ГГц (эфир)", m: wavelength(2.4e9, 299792458) },
    { name: "Wi-Fi 5 ГГц (эфир)", m: wavelength(5e9, 299792458) },
  ];

  const lab = (
    <div className="lab-layout">
      <div>
        <div className="panel">
          <h3>Параметры сигнала</h3>
          <Slider
            label="Частота f"
            value={st.logF}
            min={1.5}
            max={10}
            step={0.01}
            format={formatFreq}
            onChange={(logF) => set({ logF })}
          />
          <Slider
            label="Амплитуда напряжения U"
            value={st.amplitudeV}
            min={0.1}
            max={10}
            step={0.1}
            unit="В"
            onChange={(amplitudeV) => set({ amplitudeV })}
          />
          <Slider
            label="Сопротивление нагрузки R"
            value={st.resistanceOhm}
            min={1}
            max={1000}
            step={1}
            unit="Ом"
            onChange={(resistanceOhm) => set({ resistanceOhm })}
          />
          <SelectRow
            label="Среда распространения"
            value={st.medium}
            options={(Object.keys(MEDIA) as MediumKind[]).map((k) => ({
              value: k,
              label: MEDIA[k]!.label,
            }))}
            onChange={(medium) => set({ medium })}
          />
          <Slider
            label="Замедление времени (масштаб сцены)"
            value={Math.log10(st.timeScale)}
            min={-10}
            max={-1}
            step={0.05}
            format={(x) => `×${fmtSci(Math.pow(10, x))}`}
            onChange={(x) => set({ timeScale: Math.pow(10, x) })}
          />
          <PresetBar presets={PRESETS} active={activePreset} onPick={setSt} />
        </div>
        <div className="panel">
          <Telemetry rows={telemetry} />
        </div>
        <div className="panel">
          <h3>Звук и микрофон</h3>
          <div className="preset-bar">
            <button type="button" className={`btn${toneOn ? " accent" : ""}`} onClick={() => void toggleTone()}>
              {toneOn ? "Выключить звук" : "Включить звук"}
            </button>
            <button type="button" className={`btn${micOn ? " accent" : ""}`} onClick={() => void toggleMic()}>
              {micOn ? "Выключить микрофон" : "Микрофон"}
            </button>
          </div>
          {f < 60 || f > 2000 ? (
            <p className="mission-hint">
              Аудиовыход ограничен 60–2000 Гц: для этой частоты Tone проигрывает
              безопасную близкую частоту {fmtAudio(clampAudioFreq(f))}.
            </p>
          ) : null}
          {micError ? <p className="mission-verdict fail">{micError}</p> : null}
        </div>
        <div className="panel">
          <h3>Реальные масштабы λ</h3>
          <ul className="scale-list">
            {scaleRows.map((r) => (
              <li key={r.name}>
                {r.name}: <b>{fmtLength(r.m)}</b>
              </li>
            ))}
            <li>
              Текущий сигнал: <b>{fmtLength(lam)}</b> (λ/2 = {fmtLength(lam / 2)})
            </li>
          </ul>
          <p className="mission-hint">
            Размер антенны всегда привязан к λ: полуволновой диполь — λ/2,
            четвертьволновый штырь — λ/4.
          </p>
        </div>
      </div>
      <div className="canvas-stack">
        <SoundWaveCanvas freqHz={f} timeScale={st.timeScale} />
        <CircuitScopeCanvas
          freqHz={f}
          amplitudeV={st.amplitudeV}
          resistanceOhm={st.resistanceOhm}
          timeScale={st.timeScale}
        />
        <EmWaveCanvas freqHz={f} timeScale={st.timeScale} />
        {micOn ? <MicCanvas mic={mic} /> : null}
      </div>
    </div>
  );

  const theory = (
    <div className="theory-panel">
      <h3>От голоса к эфиру: одна цепочка энергии</h3>
      <p>
        Когда вы говорите, молекулы воздуха колеблются вокруг положений
        равновесия — возникает продольная волна сжатий и разрежений. Частицы никуда
        не улетают: переносится только энергия. Микрофон превращает эти колебания в
        переменное напряжение U(t) в проводе; электроны в проводнике колеблются по
        тому же закону, и ток I(t) = U(t)/R, а мгновенная мощность
        P(t) = U(t)²/R — удвоение амплитуды учетверяет мощность (E ~ A²).
        Антенна заставляет ток колебаться в эфире: оттуда уходит поперечная
        электромагнитная волна, где векторы E и B взаимно перпендикулярны и
        направлены поперёк распространения.
      </p>
      <h3>Частота, период, длина волны</h3>
      <Formula
        expr="T = 1/f      λ = v / f"
        vars={[
          { sym: "T", text: "период — время одного полного колебания, с" },
          { sym: "f", text: "частота, Гц (число колебаний в секунду)" },
          { sym: "λ", text: "длина волны — расстояние за один период, м" },
          { sym: "v", text: "скорость среды: 343 м/с (воздух), c = 299 792 458 м/с (эфир), 0.66·c (медный кабель)" },
        ]}
      />
      <h3>Мощность в нагрузке</h3>
      <Formula
        expr="I(t) = U(t) / R      P(t) = U(t)·I(t) = U(t)² / R"
        vars={[
          { sym: "U", text: "амплитуда напряжения, В" },
          { sym: "R", text: "сопротивление нагрузки, Ом" },
          { sym: "P", text: "мгновенная мощность, Вт; среднее = U₀²/(2R)" },
        ]}
      />
      <h3>Почему антенны такие размеров</h3>
      <p>
        Эффективно излучают структуры сравнимые с длиной волны: полуволновой
        диполь — λ/2, четвертьволновой штырь — λ/4. Голос 300 Гц в воздухе —
        λ ≈ 1.14 м (антенна была бы 57 см), FM 100 МГц — 3.0 м, Wi-Fi 2.4 ГГц —
        всего 12.5 см, поэтому антенны Wi-Fi крошечные. В кабеле скорость в ~680
        раз меньше, и та же частота даёт во много раз короче волну.
      </p>
      <h3>Энергия дБм и мВт</h3>
      <p>
        Мощности удобно считать в логарифмических единицах: 0 дБм = 1 мВт,
        30 дБм = 1 Вт. Перевод: P[дБм] = 10·log₁₀(P[мВт]); обратный —
        P[мВт] = 10^(P[дБм]/10) = {fmtSci(dbmToMilliwatt(20))} мВт для 20 дБм.
      </p>
    </div>
  );

  return (
    <>
      <ModuleTabs theory={theory} lab={lab} />
    </>
  );
}

function fmtAudio(f: number): string {
  return f >= 1000 ? `${(f / 1000).toFixed(2)} кГц` : `${f.toFixed(0)} Гц`;
}