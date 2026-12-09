import { ModuleTabs, Formula } from "../components/Panel";
import { MISSIONS } from "../physics/missions";
import { MissionAntenna } from "./missions/MissionAntenna";
import { MissionBridge } from "./missions/MissionBridge";
import { MissionImpedance } from "./missions/MissionImpedance";
import { MissionModem } from "./missions/MissionModem";

/** Модуль 5: практические задачи с автоматической проверкой через src/physics. */
export function MissionsModule() {
  const lab = (
    <>
      <p className="mission-hint" style={{ marginBottom: 14 }}>
        Все условия проверяются тем же кодом, что и лаборатории
        (<code>src/physics/</code>) — меняйте ползунки и следите за вердиктом.
      </p>
      <div className="mission-grid">
        <MissionAntenna />
        <MissionBridge />
        <MissionImpedance />
        <MissionModem />
      </div>
    </>
  );

  const theory = (
    <div className="theory-panel">
      <h3>Зачем миссии</h3>
      <p>
        Инженерное мышление — это обратная задача: не «что покажет формула», а
        «какие параметры нужны, чтобы условие выполнилось». Ниже — четыре
        типовые задачи связи; проверку каждой выполняет физический модуль
        портала, так что «на глаз» не пройдёт.
      </p>
      {MISSIONS.map((m) => (
        <div key={m.id}>
          <h3>{m.title}</h3>
          <p>{m.statement}</p>
          <p className="mission-hint">Подсказка: {m.hint}</p>
        </div>
      ))}
      <Formula
        expr="λ/2 = v/(2f)      P_rx ≥ P_чув + 15 дБ      VSWR < 1.2      R ≤ C = B·log₂(1+SNR)"
        vars={[
          { sym: "λ/2", text: "полуволновая антенна: должна укладываться в габарит" },
          { sym: "P_rx", text: "мощность на входе: с запасом на замирание ≥ 15 дБ" },
          { sym: "VSWR", text: "коэффициент стоячей волны: < 1.2 означает отражение < 1%" },
          { sym: "C", text: "ёмкость Шеннона: физический потолок любой модуляции" },
        ]}
      />
    </div>
  );

  return <ModuleTabs theory={theory} lab={lab} />;
}