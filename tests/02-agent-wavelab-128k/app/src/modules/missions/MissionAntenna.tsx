import { useState } from "react";
import { Slider, SelectRow } from "../../components/Slider";
import { checkAntennaMission, suggestFrequencyForAntenna } from "../../physics/missions";
import { MEDIA, type MediumKind } from "../../physics/waves";

/** Миссия 1: полуволновая антенна λ/2 в габарите корпуса. */
export function MissionAntenna() {
  const [freqMHz, setFreqMHz] = useState(900);
  const [medium, setMedium] = useState<MediumKind>("vacuum");
  const [enclosureCm, setEnclosureCm] = useState(20);

  const r = checkAntennaMission({ freqMHz, mediumId: medium, enclosureCm });

  const suggest = () => {
    const fHz = suggestFrequencyForAntenna((enclosureCm / 100) * 0.9, medium);
    if (Number.isFinite(fHz)) setFreqMHz(Math.round(fHz / 1e5) / 10);
  };

  return (
    <div className="panel mission-card">
      <h3>1 · Антенна в корпус</h3>
      <p className="mission-hint">
        Задача: полуволновая антенна λ/2 должна уложиться в габарит корпуса.
        Сейчас антенна {Number.isFinite(r.antennaLengthM) ? (r.antennaLengthM * 100).toFixed(1) : "—"} см.
      </p>
      <Slider label="Частота" value={freqMHz} min={30} max={6000} step={10} unit="МГц" onChange={setFreqMHz} />
      <SelectRow
        label="Среда"
        value={medium}
        options={(Object.keys(MEDIA) as MediumKind[]).map((k) => ({ value: k, label: MEDIA[k]!.label }))}
        onChange={setMedium}
      />
      <Slider label="Габарит корпуса" value={enclosureCm} min={5} max={120} step={1} unit="см" onChange={setEnclosureCm} />
      <div className="preset-bar">
        <button type="button" className="btn" onClick={suggest}>
          Подобрать частоту под габарит
        </button>
      </div>
      <div className={`mission-verdict ${r.passed ? "pass" : "fail"}`}>{r.details}</div>
    </div>
  );
}