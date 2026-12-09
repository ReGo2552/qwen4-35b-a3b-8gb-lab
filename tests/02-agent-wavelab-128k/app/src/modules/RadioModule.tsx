import { useState } from "react";
import { ModuleTabs, Telemetry, PresetBar, Formula } from "../components/Panel";
import { Slider } from "../components/Slider";
import { computeRadioLink, type RadioLinkParams } from "../physics/radio";
import { C_LIGHT, dbmToMilliwatt } from "../physics/waves";
import { fmt } from "../canvas/draw";
import { ProfileSvg } from "./radio/ProfileSvg";

const DEFAULT: RadioLinkParams = {
  distanceKm: 3,
  freqMHz: 2400,
  pTxDbm: 20,
  gTxDbi: 18,
  gRxDbi: 18,
  hTxM: 15,
  hRxM: 15,
  obstaclePosFrac: 0.5,
  obstacleHeightAboveLosM: 3,
  sensitivityDbm: -85,
};

const PRESETS: { id: string; label: string; value: RadioLinkParams }[] = [
  { id: "wifi", label: "Wi-Fi мост 2.4 ГГц · 3 км", value: { ...DEFAULT } },
  { id: "relay", label: "Релейка 18 ГГц · 5 км", value: { distanceKm: 5, freqMHz: 18000, pTxDbm: 24, gTxDbi: 34, gRxDbi: 34, hTxM: 25, hRxM: 25, obstaclePosFrac: 0.5, obstacleHeightAboveLosM: -4, sensitivityDbm: -70 } },
  { id: "nlos", label: "Город NLOS 5.8 ГГц · 1 км", value: { distanceKm: 1, freqMHz: 5800, pTxDbm: 14, gTxDbi: 8, gRxDbi: 8, hTxM: 6, hRxM: 8, obstaclePosFrac: 0.55, obstacleHeightAboveLosM: 6, sensitivityDbm: -92 } },
  { id: "lora", label: "Дальняя связь 433 МГц · 12 км", value: { distanceKm: 12, freqMHz: 433, pTxDbm: 14, gTxDbi: 6, gRxDbi: 6, hTxM: 20, hRxM: 12, obstaclePosFrac: 0.5, obstacleHeightAboveLosM: -2, sensitivityDbm: -110 } },
];

export function RadioModule() {
  const [p, setP] = useState<RadioLinkParams>(DEFAULT);
  const link = computeRadioLink(p);
  const lambda = p.freqMHz > 0 ? C_LIGHT / (p.freqMHz * 1e6) : 0;
  const prxMw = dbmToMilliwatt(link.prxDdbm);

  const set = (patch: Partial<RadioLinkParams>) => setP((s) => ({ ...s, ...patch }));
  const activePreset = PRESETS.find((pr) =>
    Object.keys(pr.value).every((k) => pr.value[k as keyof RadioLinkParams] === p[k as keyof RadioLinkParams]),
  )?.id;

  const statusLabel =
    link.status === "stable" ? "Стабилен" : link.status === "degraded" ? "Деградация" : "Обрыв";

  const telemetry = [
    { label: "FSPL", value: `${fmt(link.fsplDb, 2)} дБ` },
    { label: "r₁ в препятствии", value: `${fmt(link.fresnel1M, 2)} м` },
    { label: "Перекрытие зоны Френеля", value: `${fmt(link.fresnelObstructionPercent, 1)} %`, tone: link.fresnelObstructionPercent > 60 ? ("bad" as const) : link.fresnelObstructionPercent > 40 ? ("warn" as const) : ("ok" as const) },
    { label: "Дифракционные потери L_diff", value: `${fmt(link.diffractionLossDb, 2)} дБ`, tone: link.diffractionLossDb > 10 ? ("warn" as const) : undefined },
    { label: "P_rx", value: `${fmt(link.prxDdbm, 1)} дБм` },
    { label: "P_rx в мВт", value: Number.isFinite(prxMw) ? (prxMw < 0.001 ? `${prxMw.toExponential(2)} мВт` : `${fmt(prxMw, 4)} мВт`) : "—" },
    { label: "Fade Margin", value: `${fmt(link.fadeMarginDb, 1)} дБ`, tone: link.fadeMarginDb < 0 ? ("bad" as const) : link.fadeMarginDb < 10 ? ("warn" as const) : ("ok" as const) },
  ];

  const lab = (
    <div className="lab-layout">
      <div>
        <div className="panel">
          <h3>Параметры линка</h3>
          <Slider label="Дистанция" value={p.distanceKm} min={0.1} max={40} step={0.1} unit="км" onChange={(distanceKm) => set({ distanceKm })} />
          <Slider label="Частота" value={p.freqMHz} min={100} max={60000} step={50} format={(v) => (v >= 1000 ? `${(v / 1000).toFixed(1)} ГГц` : `${v} МГц`)} onChange={(freqMHz) => set({ freqMHz })} />
          <Slider label="Мощность передатчика" value={p.pTxDbm} min={0} max={40} step={1} unit="дБм" onChange={(pTxDbm) => set({ pTxDbm })} />
          <Slider label="Усиление TX" value={p.gTxDbi} min={0} max={40} step={0.5} unit="дБи" onChange={(gTxDbi) => set({ gTxDbi })} />
          <Slider label="Усиление RX" value={p.gRxDbi} min={0} max={40} step={0.5} unit="дБи" onChange={(gRxDbi) => set({ gRxDbi })} />
          <Slider label="Высота мачты TX" value={p.hTxM} min={2} max={80} step={1} unit="м" onChange={(hTxM) => set({ hTxM })} />
          <Slider label="Высота мачты RX" value={p.hRxM} min={2} max={80} step={1} unit="м" onChange={(hRxM) => set({ hRxM })} />
          <Slider label="Позиция препятствия" value={p.obstaclePosFrac} min={0.05} max={0.95} step={0.01} format={(v) => `${(v * p.distanceKm).toFixed(2)} км`} onChange={(obstaclePosFrac) => set({ obstaclePosFrac })} />
          <Slider label="Высота препятствия над LOS" value={p.obstacleHeightAboveLosM} min={-15} max={40} step={0.5} unit="м" onChange={(obstacleHeightAboveLosM) => set({ obstacleHeightAboveLosM })} />
          <Slider label="Чувствительность приёмника" value={p.sensitivityDbm} min={-110} max={-50} step={1} unit="дБм" onChange={(sensitivityDbm) => set({ sensitivityDbm })} />
          <PresetBar presets={PRESETS} active={activePreset} onPick={setP} />
        </div>
        <div className="panel">
          <Telemetry rows={telemetry} />
          <p style={{ marginTop: 10 }}>
            Статус линка:{" "}
            <span className={`status-badge ${link.status}`}>{statusLabel}</span>
          </p>
        </div>
      </div>
      <div className="canvas-stack">
        <ProfileSvg params={p} lambdaM={lambda} onChange={set} />
        <div className="legend">
          <span className="chip"><span className="swatch" style={{ background: "#6fa8ff" }} /> 1-я зона Френеля (r₁)</span>
          <span className="chip"><span className="swatch" style={{ background: "#2c5a8f" }} /> критическая 60% зона</span>
          <span className="chip"><span className="swatch" style={{ background: "#38d996" }} /> линия прямой видимости</span>
        </div>
      </div>
    </div>
  );

  const theory = (
    <div className="theory-panel">
      <h3>Как слабееет радиосигнал</h3>
      <p>
        Даже в условиях вакуума энергия «размазывается» по сфере: чем
        дальше приёмник и чем выше частота, тем больше потери. Эту базу задаёт
        затухание в свободном пространстве (FSPL). Всё считается в строгих единицах
        СИ: distance — в метрах, частота — в герцах.
      </p>
      <Formula
        expr="FSPL(дБ) = 20·log₁₀(d[м]) + 20·log₁₀(f[Гц]) + 20·log₁₀(4π/c)"
        vars={[
          { sym: "d", text: "дистанция передатчик–приёмник, метры" },
          { sym: "f", text: "частота, Гц" },
          { sym: "c", text: "скорость света, 299 792 458 м/с" },
        ]}
      />
      <h3>Уравнение Фрииса</h3>
      <Formula
        expr="P_rx(дБм) = P_tx + G_tx + G_rx − FSPL − L_diff"
        vars={[
          { sym: "P_tx", text: "мощность передатчика, дБм (0 дБм = 1 мВт)" },
          { sym: "G_tx, G_rx", text: "усиление антенн, дБи" },
          { sym: "L_diff", text: "дифракционные потери за препятствием, дБ" },
        ]}
      />
      <h3>Зона Френеля</h3>
      <p>
        Между передатчиком и приёмником «кипит» эллипсоид — зона Френеля. Для
        чистой радиовидимости нужно, чтобы препятствие не залезало в неё:
      </p>
      <Formula
        expr="r₁ = √(λ · d₁ · d₂ / (d₁ + d₂))"
        vars={[
          { sym: "r₁", text: "радиус 1-й зоны Френеля в точке препятствия, м" },
          { sym: "λ", text: "длина волны, м" },
          { sym: "d₁, d₂", text: "расстояния до препятствия и приёмника, м" },
        ]}
      />
      <p>
        На практике достаточно очистить 60% зоны — дальше растут дифракционные
        потери, которые описывает модель «острого клина» ITU-R P.526:
      </p>
      <Formula
        expr="v = h·√(2(d₁+d₂)/(λ·d₁·d₂));  при v > −0.78: L_diff = 6.9 + 20·log₁₀(√((v−0.1)²+1) + v − 0.1)"
        vars={[
          { sym: "h", text: "возвышение препятствия над линией LOS, м (отрицательное — под LOS, потерь нет)" },
          { sym: "v", text: "безразмерный параметр дифракции" },
          { sym: "L_diff", text: "потери, дБ; при v ≤ −0.78 равны нулю" },
        ]}
      />
      <h3>Запас на замирание</h3>
      <p>
        Fade Margin = P_rx − порога чувствительности. Отрицательный запас — обрыв
        связи; 0–10 дБ — деградация в погоду; 15+ дБ — инженерный стандарт
        надёжного моста.
      </p>
    </div>
  );

  return <ModuleTabs theory={theory} lab={lab} />;
}