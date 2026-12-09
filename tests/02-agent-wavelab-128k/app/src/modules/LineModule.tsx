import { useState } from "react";
import { ModuleTabs, Telemetry, PresetBar, Formula } from "../components/Panel";
import { Slider, SelectRow, CheckboxRow } from "../components/Slider";
import {
  reflectionCoefficient,
  vswr,
  reflectedPowerFraction,
  deliveredPowerFraction,
  returnLossDb,
} from "../physics/transmissionLine";
import { C_LIGHT } from "../physics/waves";
import { fmt } from "../canvas/draw";
import { LineCanvas, type LineMode } from "./line/LineCanvas";

interface LineState {
  z0Ohm: number;
  zLoadInput: number;
  /** true = обрыв (Z_L = Infinity). */
  open: boolean;
  freqMHz: number;
  attenuationDb: number;
  mode: LineMode;
  showIncident: boolean;
  showReflected: boolean;
  showTotal: boolean;
  timeScale: number;
}

const DEFAULT: LineState = {
  z0Ohm: 50,
  zLoadInput: 50,
  open: false,
  freqMHz: 100,
  attenuationDb: 1,
  mode: "sine",
  showIncident: true,
  showReflected: true,
  showTotal: true,
  timeScale: 1,
};

const PRESETS: { id: string; label: string; value: LineState }[] = [
  { id: "matched", label: "Коаксиал 50 Ом — согласовано", value: { ...DEFAULT } },
  { id: "open", label: "Коаксиал 50 Ом — обрыв кабеля", value: { ...DEFAULT, zLoadInput: 500, open: true } },
  { id: "short", label: "Коаксиал 50 Ом — КЗ", value: { ...DEFAULT, zLoadInput: 0 } },
  { id: "tv75", label: "Видеокабель 75 Ом — рассогласование 300 Ом", value: { ...DEFAULT, z0Ohm: 75, zLoadInput: 300 } },
];

export function LineModule() {
  const [st, setSt] = useState<LineState>(DEFAULT);
  const zLoad = st.open ? Infinity : st.zLoadInput;

  const gamma = reflectionCoefficient(zLoad, st.z0Ohm);
  const v = vswr(zLoad, st.z0Ohm);
  const refl = reflectedPowerFraction(zLoad, st.z0Ohm);
  const delivered = deliveredPowerFraction(zLoad, st.z0Ohm);
  const rl = returnLossDb(zLoad, st.z0Ohm);
  const lambdaM = st.freqMHz > 0 ? (0.66 * C_LIGHT) / (st.freqMHz * 1e6) : 0;

  const set = (patch: Partial<LineState>) => setSt((s) => ({ ...s, ...patch }));
  const activePreset = PRESETS.find((p) =>
    Object.keys(p.value).every(
      (k) =>
        p.value[k as keyof LineState] === st[k as keyof LineState] &&
        (k !== "zLoadInput" || p.value.open === st.open),
    ),
  )?.id;

  const telemetry = [
    { label: "Коэффициент отражения Γ", value: Number.isFinite(gamma) ? fmt(gamma, 3) : "—" },
    { label: "КСВ (VSWR)", value: Number.isFinite(v) ? fmt(v, 2) : "∞", tone: v < 1.5 ? ("ok" as const) : v < 3 ? ("warn" as const) : ("bad" as const) },
    { label: "Отражённая мощность", value: `${fmt(refl * 100, 2)} %`, tone: refl < 0.01 ? ("ok" as const) : refl > 0.5 ? ("bad" as const) : ("warn" as const) },
    { label: "Мощность в нагрузке", value: `${fmt(delivered * 100, 2)} %` },
    { label: "Обратные потери RL", value: Number.isFinite(rl) ? `${fmt(rl, 1)} дБ` : "∞ дБ (идеал)" },
    { label: "λ в кабеле (0.66c)", value: lambdaM >= 1 ? `${fmt(lambdaM, 2)} м` : `${fmt(lambdaM * 100, 1)} см` },
  ];

  const lab = (
    <div className="lab-layout">
      <div>
        <div className="panel">
          <h3>Линия и нагрузка</h3>
          <SelectRow
            label="Волновое сопротивление Z₀"
            value={String(st.z0Ohm)}
            options={[
              { value: "50", label: "50 Ом (радиотракт)" },
              { value: "75", label: "75 Ом (видеокабель)" },
              { value: "100", label: "100 Ом (витая пара)" },
            ]}
            onChange={(val) => set({ z0Ohm: Number(val) })}
          />
          <Slider
            label="Сопротивление нагрузки Z_L"
            value={st.zLoadInput}
            min={0}
            max={500}
            step={1}
            unit="Ом"
            format={(x) => (st.open ? "∞ (обрыв)" : `${x} Ом`)}
            onChange={(zLoadInput) => set({ zLoadInput, open: false })}
          />
          <div className="preset-bar">
            <button type="button" className="btn danger" onClick={() => set({ zLoadInput: 0, open: false })}>
              КЗ (0 Ом)
            </button>
            <button type="button" className="btn accent" onClick={() => set({ zLoadInput: st.z0Ohm, open: false })}>
              Согласовано
            </button>
            <button type="button" className="btn" onClick={() => set({ open: true })}>
              Обрыв (Z_L = ∞)
            </button>
          </div>
          <Slider label="Частота" value={st.freqMHz} min={1} max={3000} step={1} unit="МГц" onChange={(freqMHz) => set({ freqMHz })} />
          <Slider label="Затухание кабеля" value={st.attenuationDb} min={0} max={10} step={0.1} unit="дБ" onChange={(attenuationDb) => set({ attenuationDb })} />
        </div>
        <div className="panel">
          <h3>Режим анимации</h3>
          <SelectRow
            label="Возбуждение"
            value={st.mode}
            options={[
              { value: "sine", label: "Синусоида (стоячая волна)" },
              { value: "pulse", label: "Одиночный импульс" },
            ]}
            onChange={(mode) => set({ mode })}
          />
          {st.mode === "sine" ? (
            <>
              <CheckboxRow label="Падающая волна" checked={st.showIncident} onChange={(showIncident) => set({ showIncident })} />
              <CheckboxRow label="Отражённая волна" checked={st.showReflected} onChange={(showReflected) => set({ showReflected })} />
              <CheckboxRow label="Сумма (стоячая волна)" checked={st.showTotal} onChange={(showTotal) => set({ showTotal })} />
            </>
          ) : null}
          <Slider
            label="Скорость анимации"
            value={st.timeScale}
            min={0.1}
            max={3}
            step={0.1}
            unit="×"
            onChange={(timeScale) => set({ timeScale })}
          />
          <PresetBar presets={PRESETS} active={activePreset} onPick={setSt} />
        </div>
        <div className="panel">
          <Telemetry rows={telemetry} />
        </div>
      </div>
      <div className="canvas-stack">
        <LineCanvas
          z0Ohm={st.z0Ohm}
          zLoadOhm={zLoad}
          attenuationDb={st.attenuationDb}
          mode={st.mode}
          showIncident={st.showIncident}
          showReflected={st.showReflected}
          showTotal={st.showTotal}
          timeScale={st.timeScale}
        />
        {st.mode === "sine" ? (
          <div className="legend">
            <span className="chip"><span className="swatch" style={{ background: "#f5b83d" }} /> падающая</span>
            <span className="chip"><span className="swatch" style={{ background: "#e2606c" }} /> отражённая</span>
            <span className="chip"><span className="swatch" style={{ background: "#38d996" }} /> суммарная</span>
          </div>
        ) : null}
      </div>
    </div>
  );

  const theory = (
    <div className="theory-panel">
      <h3>Почему кабель «звенит»</h3>
      <p>
        Когда длина кабеля сравнима с длиной волны, он перестаёт быть просто
        проводом: бежит волна, доходит до нагрузки и часть энергии
        возвращается назад. Итог определяет импеданс нагрузки: если Z_L равен
        Z₀ — волна поглощается целиком; если нет — возникает отражение и
        стоит волна с пучностями и узлами.
      </p>
      <Formula
        expr="Γ = (Z_L − Z₀) / (Z_L + Z₀)"
        vars={[
          { sym: "Γ", text: "коэффициент отражения: −1 при КЗ (Z_L = 0), 0 при согласовании, +1 при обрыве" },
          { sym: "Z_L", text: "сопротивление нагрузки, Ом" },
          { sym: "Z₀", text: "волновое сопротивление линии: 50 / 75 / 100 Ом" },
        ]}
      />
      <h3>КСВ и отражённая мощность</h3>
      <Formula
        expr="VSWR = (1 + |Γ|) / (1 − |Γ|);   P_отр = |Γ|² ;   RL = −20·log₁₀|Γ|"
        vars={[
          { sym: "VSWR", text: "коэффициент стоячей волны: 1 — идеал, ∞ при полном отражении" },
          { sym: "P_отр", text: "доля отражённой мощности; при КЗ и обрыве равна 100%" },
          { sym: "RL", text: "обратные потери в дБ; ∞ дБ означает идеальное согласование" },
        ]}
      />
      <h3>Два режима наблюдения</h3>
      <p>
        В режиме синусоиды видно стационарную картину: падающая и отражённая
        волны сложением образуют стоячую — при КЗ напряжение на нагрузке всегда
        ноль (узел), при обрыве — удвоено (пучность). В импульсном режиме тот же
        факт читается напрямую: гауссов импульс добегает до нагрузки и
        возвращается инвертированным (КЗ) или в фазе (обрыв) — именно так
        ловят обрывы в кабелях рефлектонетры.
      </p>
    </div>
  );

  return <ModuleTabs theory={theory} lab={lab} />;
}