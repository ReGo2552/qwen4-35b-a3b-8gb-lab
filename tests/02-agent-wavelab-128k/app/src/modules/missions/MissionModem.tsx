import { useState } from "react";
import { Slider, SelectRow } from "../../components/Slider";
import { checkModemMission } from "../../physics/missions";
import { MODULATIONS, type ModulationKind } from "../../physics/modulation";

/** Миссия 4: целевая скорость при BER < 1e-4 без нарушения Шеннона. */
export function MissionModem() {
  const [kind, setKind] = useState<ModulationKind>("bpsk");
  const [bandwidthMhz, setBandwidthMhz] = useState(5);
  const [snrDb, setSnrDb] = useState(15);
  const [targetMbps, setTargetMbps] = useState(20);

  const r = checkModemMission({ kind, bandwidthMhz, snrDb, targetMbps });

  return (
    <div className="panel mission-card">
      <h3>4 · Скоростной модем</h3>
      <p className="mission-hint">
        Задача: достичь {targetMbps} Мбит/с при BER &lt; 1e-4 и не выйти за
        предел Шеннона канала.
      </p>
      <SelectRow
        label="Модуляция"
        value={kind}
        options={(Object.keys(MODULATIONS) as ModulationKind[]).map((k) => ({
          value: k,
          label: MODULATIONS[k]!.label,
        }))}
        onChange={setKind}
      />
      <Slider label="Полоса B" value={bandwidthMhz} min={1} max={40} step={1} unit="МГц" onChange={setBandwidthMhz} />
      <Slider label="SNR канала" value={snrDb} min={0} max={35} step={1} unit="дБ" onChange={setSnrDb} />
      <Slider label="Целевая скорость" value={targetMbps} min={1} max={100} step={1} unit="Мбит/с" onChange={setTargetMbps} />
      <div className={`mission-verdict ${r.passed ? "pass" : "fail"}`}>{r.details}</div>
    </div>
  );
}