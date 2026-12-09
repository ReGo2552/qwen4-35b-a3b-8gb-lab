import { useState } from "react";
import { Slider, SelectRow } from "../../components/Slider";
import { checkImpedanceMission } from "../../physics/missions";

/** Миссия 3: согласование линии до VSWR < 1.2 и отражения < 1%. */
export function MissionImpedance() {
  const [z0, setZ0] = useState("50");
  const [zLoad, setZLoad] = useState(120);
  const z0n = Number(z0);
  const r = checkImpedanceMission(zLoad, z0n);

  return (
    <div className="panel mission-card">
      <h3>3 · Согласование линии</h3>
      <p className="mission-hint">
        Задача: КСВ &lt; 1.2 и отражённая мощность &lt; 1%. Подберите Z_L под
        линию.
      </p>
      <SelectRow
        label="Линия Z₀"
        value={z0}
        options={[
          { value: "50", label: "50 Ом" },
          { value: "75", label: "75 Ом" },
          { value: "100", label: "100 Ом" },
        ]}
        onChange={setZ0}
      />
      <Slider label="Сопротивление нагрузки Z_L" value={zLoad} min={10} max={400} step={1} unit="Ом" onChange={setZLoad} />
      <div className={`mission-verdict ${r.passed ? "pass" : "fail"}`}>{r.details}</div>
    </div>
  );
}