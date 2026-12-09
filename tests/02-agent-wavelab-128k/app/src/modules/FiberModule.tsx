import { useState } from "react";
import { ModuleTabs, Telemetry, PresetBar, Formula } from "../components/Panel";
import { Slider, SelectRow } from "../components/Slider";
import {
  criticalAngleRad,
  numericalAperture,
  acceptanceAngleRad,
  FIBER_WINDOWS,
  fiberAttenuationDb,
  fiberOutputPowerFraction,
  pulseBroadening,
} from "../physics/fiber";
import { fmt } from "../canvas/draw";
import { FiberCanvas } from "./fiber/FiberCanvas";
import { PulseCanvas } from "./fiber/PulseCanvas";

interface FiberState {
  /** Угол ввода луча к оси волокна, градусы. */
  angleDeg: number;
  n1: number;
  n2: number;
  wavelengthNm: number;
  lengthKm: number;
  dispersionNsPerKm: number;
}

const DEFAULT: FiberState = {
  angleDeg: 5,
  n1: 1.48,
  n2: 1.46,
  wavelengthNm: 1550,
  lengthKm: 20,
  dispersionNsPerKm: 0.2,
};

const PRESETS: { id: string; label: string; value: FiberState }[] = [
  { id: "mm850", label: "Мультимод 850 нм", value: { angleDeg: 6, n1: 1.5, n2: 1.48, wavelengthNm: 850, lengthKm: 1, dispersionNsPerKm: 2 } },
  { id: "sm1310", label: "Одномод 1310 нм", value: { angleDeg: 3, n1: 1.46, n2: 1.44, wavelengthNm: 1310, lengthKm: 30, dispersionNsPerKm: 0.05 } },
  { id: "sm1550", label: "Одномод 1550 нм", value: { ...DEFAULT } },
  { id: "no-tir", label: "Потеря TIR (n₁ ≤ n₂)", value: { ...DEFAULT, n1: 1.46, n2: 1.48 } },
];

const SIGMA_IN = 1;

export function FiberModule() {
  const [st, setSt] = useState<FiberState>(DEFAULT);

  const tc = criticalAngleRad(st.n1, st.n2);
  const na = numericalAperture(st.n1, st.n2);
  const acc = acceptanceAngleRad(st.n1, st.n2);
  const critFromAxis = Number.isFinite(tc) ? Math.PI / 2 - tc : NaN;
  const window = FIBER_WINDOWS.find((wn) => wn.wavelengthNm === st.wavelengthNm);
  const alpha = window?.attenuationDbPerKm ?? 0;
  const lossDb = fiberAttenuationDb(alpha, st.lengthKm);
  const powerFrac = fiberOutputPowerFraction(lossDb);
  const sigmaOut = pulseBroadening(SIGMA_IN, st.dispersionNsPerKm, st.lengthKm);
  const guided = Number.isFinite(critFromAxis) && st.angleDeg < (critFromAxis * 180) / Math.PI;

  const set = (patch: Partial<FiberState>) => setSt((s) => ({ ...s, ...patch }));
  const activePreset = PRESETS.find((p) =>
    Object.keys(p.value).every((k) => p.value[k as keyof FiberState] === st[k as keyof FiberState]),
  )?.id;

  const telemetry = [
    { label: "Критический угол θc", value: Number.isFinite(tc) ? `${fmt((tc * 180) / Math.PI, 2)}°` : "нет (n₁ ≤ n₂)", tone: Number.isFinite(tc) ? undefined : ("bad" as const) },
    { label: "Числовая апертура NA", value: fmt(na, 4) },
    { label: "Угол приёма θ_acc", value: Number.isFinite(acc) ? `${fmt((acc * 180) / Math.PI, 2)}°` : "—" },
    { label: "Режим ведения луча", value: guided ? "TIR: свет в сердцевине" : "преломление: потеря", tone: guided ? ("ok" as const) : ("bad" as const) },
    { label: "Затухание на трассе", value: `${fmt(lossDb, 2)} дБ` },
    { label: "Выходная мощность", value: `${fmt(powerFrac * 100, 2)} %` },
    { label: "σ импульса: вход → выход", value: `${fmt(SIGMA_IN, 2)} → ${fmt(sigmaOut, 2)}` },
    { label: "Уширение", value: `${fmt((sigmaOut / SIGMA_IN - 1) * 100, 1)} %` },
  ];

  const lab = (
    <div className="lab-layout">
      <div>
        <div className="panel">
          <h3>Параметры волокна</h3>
          <Slider label="Угол ввода луча (к оси)" value={st.angleDeg} min={0} max={25} step={0.1} unit="°" onChange={(angleDeg) => set({ angleDeg })} />
          <Slider label="Показатель преломления n₁ (сердцевина)" value={st.n1} min={1.3} max={1.6} step={0.005} onChange={(n1) => set({ n1 })} />
          <Slider label="Показатель преломления n₂ (оболочка)" value={st.n2} min={1.3} max={1.6} step={0.005} onChange={(n2) => set({ n2 })} />
          <SelectRow
            label="Длина волны"
            value={String(st.wavelengthNm)}
            options={FIBER_WINDOWS.map((wn) => ({
              value: String(wn.wavelengthNm),
              label: `${wn.label} · ${wn.attenuationDbPerKm} дБ/км`,
            }))}
            onChange={(v) => set({ wavelengthNm: Number(v) })}
          />
          <Slider label="Длина трассы" value={st.lengthKm} min={0} max={80} step={1} unit="км" onChange={(lengthKm) => set({ lengthKm })} />
          <Slider label="Дисперсия D" value={st.dispersionNsPerKm} min={0} max={3} step={0.05} unit="нс/км" onChange={(dispersionNsPerKm) => set({ dispersionNsPerKm })} />
          <PresetBar presets={PRESETS} active={activePreset} onPick={setSt} />
        </div>
        <div className="panel">
          <Telemetry rows={telemetry} />
        </div>
      </div>
      <div className="canvas-stack">
        <FiberCanvas
          angleDeg={st.angleDeg}
          n1={st.n1}
          n2={st.n2}
          criticalAngleFromAxisRad={critFromAxis}
        />
        <PulseCanvas sigmaIn={SIGMA_IN} sigmaOut={sigmaOut} amplitudeFraction={powerFrac} />
      </div>
    </div>
  );

  const theory = (
    <div className="theory-panel">
      <h3>Почему свет не выходит из стекла</h3>
      <p>
        Волокно — это стеклянная сердцевина с показателем n₁ и оболочка с
        меньшим показателем n₂. Луч, идущий почти вдоль оси, падает на границу сердцевина/оболочка
        под большим углом — больше критического — и целиком
        отражается обратно внутрь сердцевины. Это полное внутреннее отражение
        (TIR), и именно оно удерживает свет на десятки километров.
      </p>
      <Formula
        expr="n₁·sin θ₁ = n₂·sin θ₂      θc = arcsin(n₂/n₁)"
        vars={[
          { sym: "θ₁, θ₂", text: "углы падения и преломления от нормали" },
          { sym: "θc", text: "критический угол: при θ > θc преломлённый луч исчезает (TIR); существует только при n₁ > n₂" },
          { sym: "n₁, n₂", text: "показатели преломления сердцевины и оболочки" },
        ]}
      />
      <h3>Числовая апертура</h3>
      <Formula
        expr="NA = √(n₁² − n₂²)      θ_acc = arcsin(NA)"
        vars={[
          { sym: "NA", text: "числовая апертура — световой конус, который волокно способно принять" },
          { sym: "θ_acc", text: "угол приёма: лучи вне конуса уходят в оболочку и теряются" },
        ]}
      />
      <h3>Затухание и дисперсия</h3>
      <p>
        Стекло прозрачно в «окнах» 850 / 1310 / 1550 нм с затуханием 2.5 /
        0.35 / 0.20 дБ/км соответственно — поэтому магистрали работают на 1550
        нм. Импульс размывается: σ_out = √(σ_in² + (D·L)²), где D — дисперсия
        (нс/км), L — длина. Уширение ограничивает скорость: соседние биты
        начинают перекрываться.
      </p>
    </div>
  );

  return <ModuleTabs theory={theory} lab={lab} />;
}