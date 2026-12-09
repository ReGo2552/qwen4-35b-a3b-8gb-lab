import { useState } from "react";
import { Slider } from "../../components/Slider";
import { checkRadioBridgeMission } from "../../physics/missions";
import { losHeightAt, type RadioLinkParams } from "../../physics/radio";

const HILL_HEIGHT_M = 8; // холм закреплён на земле: 8 м над землёй
const OBSTACLE_POS = 0.5; // середина трассы

interface MissionState {
  distanceKm: number;
  freqMHz: number;
  pTxDbm: number;
  gDbi: number;
  hMastM: number;
}

const START: MissionState = {
  distanceKm: 4,
  freqMHz: 5800,
  pTxDbm: 30,
  gDbi: 18,
  hMastM: 3,
};

/**
 * Миссия 2: радиомост. Холм фиксирован относительно земли, поэтому подъём
 * мачт поднимает LOS выше вершины — перекрытие зоны Френеля реально падает.
 */
export function MissionBridge() {
  const [s, setS] = useState<MissionState>(START);
  const set = (patch: Partial<MissionState>) => setS((v) => ({ ...v, ...patch }));

  // Высота холма над линией прямой видимости в его точке
  const losAtHill = losHeightAt(OBSTACLE_POS, s.hMastM, s.hMastM);
  const params: RadioLinkParams = {
    distanceKm: s.distanceKm,
    freqMHz: s.freqMHz,
    pTxDbm: s.pTxDbm,
    gTxDbi: s.gDbi,
    gRxDbi: s.gDbi,
    hTxM: s.hMastM,
    hRxM: s.hMastM,
    obstaclePosFrac: OBSTACLE_POS,
    obstacleHeightAboveLosM: HILL_HEIGHT_M - losAtHill,
    sensitivityDbm: -85,
  };
  const r = checkRadioBridgeMission(params);

  return (
    <div className="panel mission-card">
      <h3>2 · Радиомост через холм</h3>
      <p className="mission-hint">
        Задача: Fade Margin ≥ 15 дБ и перекрытие 1-й зоны Френеля &lt; 40%.
        Посередине трассы холм {HILL_HEIGHT_M} м над землёй; мачты — {s.hMastM} м.
        Поднимайте мачты: LOS уйдёт выше вершины, и перекрытие упадёт.
      </p>
      <Slider label="Высота мачт TX/RX" value={s.hMastM} min={2} max={40} step={1} unit="м" onChange={(hMastM) => set({ hMastM })} />
      <Slider label="Дистанция" value={s.distanceKm} min={0.5} max={15} step={0.5} unit="км" onChange={(distanceKm) => set({ distanceKm })} />
      <Slider label="Частота" value={s.freqMHz} min={300} max={6000} step={50} unit="МГц" onChange={(freqMHz) => set({ freqMHz })} />
      <Slider label="Мощность TX" value={s.pTxDbm} min={0} max={36} step={1} unit="дБм" onChange={(pTxDbm) => set({ pTxDbm })} />
      <Slider label="Усиление антенн" value={s.gDbi} min={0} max={30} step={1} unit="дБи" onChange={(gDbi) => set({ gDbi })} />
      <div className={`mission-verdict ${r.passed ? "pass" : "fail"}`}>{r.details}</div>
    </div>
  );
}