import { useCallback, useRef } from "react";
import { computeRadioLink, type RadioLinkParams } from "../../physics/radio";
import { fresnelRadius1 } from "../../physics/radio";
import { fmt } from "../../canvas/draw";

const VB_W = 1000;
const VB_H = 430;
const X0 = 56;
const X1 = 944;
const GROUND_Y = 390;

interface Props {
  params: RadioLinkParams;
  lambdaM: number;
  onChange: (patch: Partial<RadioLinkParams>) => void;
}

/**
 * SVG-профиль трассы: вышки, LOS, 100%-я и 60%-я зоны Френеля,
 * перемещаемое препятствие (перетаскивание мышью).
 */
export function ProfileSvg({ params, lambdaM, onChange }: Props) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef(false);

  const dM = Math.max(1, params.distanceKm * 1000);
  const link = computeRadioLink(params);

  const maxH = Math.max(
    params.hTxM,
    params.hRxM,
    30,
    Math.max(0, params.obstacleHeightAboveLosM) + 20,
  );
  const yScale = (GROUND_Y - 40) / (maxH * 1.25);
  const xOf = (frac: number) => X0 + frac * (X1 - X0);
  const yOf = (hM: number) => GROUND_Y - hM * yScale;

  const hTxTop = yOf(params.hTxM);
  const hRxTop = yOf(params.hRxM);
  const xObs = xOf(params.obstaclePosFrac);
  const losHAtObs =
    params.hTxM + (params.hRxM - params.hTxM) * params.obstaclePosFrac;
  const obsTop = losHAtObs + params.obstacleHeightAboveLosM;

  // Полигоны зон Френеля (критерий: r и 0.6*r)
  const zonePath = useCallback(
    (frac: number): string => {
      const steps = 90;
      const up: string[] = [];
      const down: string[] = [];
      for (let i = 0; i <= steps; i++) {
        const fr = i / steps;
        const dm1 = dM * fr;
        const dm2 = dM * (1 - fr);
        const r = fresnelRadius1(lambdaM, Math.max(dm1, 1), Math.max(dm2, 1)) * frac;
        const hLos = params.hTxM + (params.hRxM - params.hTxM) * fr;
        up.push(`${xOf(fr).toFixed(1)},${yOf(hLos + r).toFixed(1)}`);
        down.push(`${xOf(1 - fr).toFixed(1)},${yOf(params.hTxM + (params.hRxM - params.hTxM) * (1 - fr) - fresnelRadius1(lambdaM, Math.max(dM * (1 - fr), 1), Math.max(dM * fr, 1)) * frac).toFixed(1)}`);
      }
      return `M ${up.join(" L ")} L ${down.join(" L ")} Z`;
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dM, lambdaM, params.hTxM, params.hRxM],
  );

  const zone100 = zonePath(1);
  const zone60 = zonePath(0.6);

  const toLocal = (e: React.PointerEvent): { x: number; y: number } | null => {
    const svg = svgRef.current;
    if (!svg) return null;
    const rect = svg.getBoundingClientRect();
    return {
      x: ((e.clientX - rect.left) / rect.width) * VB_W,
      y: ((e.clientY - rect.top) / rect.height) * VB_H,
    };
  };

  const onPointerDown = (e: React.PointerEvent) => {
    const loc = toLocal(e);
    if (!loc) return;
    if (Math.abs(loc.x - xObs) < 40) {
      dragRef.current = true;
      (e.target as Element).setPointerCapture?.(e.pointerId);
    }
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (!dragRef.current) return;
    const loc = toLocal(e);
    if (!loc) return;
    const frac = Math.min(0.95, Math.max(0.05, (loc.x - X0) / (X1 - X0)));
    const hWorld = (GROUND_Y - loc.y) / yScale;
    const losH = params.hTxM + (params.hRxM - params.hTxM) * frac;
    const above = Math.min(40, Math.max(-15, hWorld - losH));
    onChange({ obstaclePosFrac: frac, obstacleHeightAboveLosM: above });
  };

  const onPointerUp = () => {
    dragRef.current = false;
  };

  const statusColor =
    link.status === "stable" ? "#38d996" : link.status === "degraded" ? "#f5b83d" : "#e2606c";

  return (
    <div className="canvas-box">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${VB_W} ${VB_H}`}
        style={{ width: "100%", height: "auto", display: "block", touchAction: "none" }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        role="img"
        aria-label="Профиль радиотрассы"
      >
        <rect x={0} y={0} width={VB_W} height={VB_H} fill="#0b1220" />
        {/* Земля */}
        <rect x={0} y={GROUND_Y} width={VB_W} height={VB_H - GROUND_Y} fill="#16233a" />
        <line x1={0} y1={GROUND_Y} x2={VB_W} y2={GROUND_Y} stroke="#2c415f" />

        {/* Зоны Френеля */}
        <path d={zone100} fill="rgba(111, 168, 255, 0.10)" stroke="rgba(111, 168, 255, 0.45)" strokeDasharray="6 4" />
        <path d={zone60} fill="rgba(111, 168, 255, 0.14)" stroke="rgba(111, 168, 255, 0.7)" />

        {/* LOS */}
        <line x1={X0} y1={hTxTop} x2={X1} y2={hRxTop} stroke={statusColor} strokeWidth={1.6} strokeDasharray="2 4" />

        {/* Вышки */}
        <Tower x={X0} topY={hTxTop} />
        <Tower x={X1} topY={hRxTop} />
        <text x={X0 - 30} y={hTxTop - 8} fill="#8fa3bf" fontSize={12}>TX</text>
        <text x={X1 - 12} y={hRxTop - 8} fill="#8fa3bf" fontSize={12}>RX</text>

        {/* Препятствие */}
        <rect
          x={xObs - 7}
          y={Math.min(yOf(obsTop), GROUND_Y - 2)}
          width={14}
          height={Math.max(2, GROUND_Y - yOf(obsTop))}
          fill="#3a2530"
          stroke="#e2606c"
        />
        <circle cx={xObs} cy={yOf(obsTop)} r={9} fill="#e2606c" style={{ cursor: "grab" }} />
        <text x={xObs - 60} y={yOf(obsTop) - 14} fill="#e2606c" fontSize={12}>
          препятствие · {fmt(params.obstacleHeightAboveLosM, 1)} м над LOS
        </text>

        {/* Подписи зон */}
        <text x={X0 + 8} y={30} fill="#6fa8ff" fontSize={12}>
          1-я зона Френеля: r₁ = {fmt(link.fresnel1M, 1)} м · перекрытие {fmt(link.fresnelObstructionPercent, 0)}%
        </text>
        <text x={X0 + 8} y={VB_H - 10} fill="#8fa3bf" fontSize={12}>
          дист. {fmt(params.distanceKm, 2)} км · перетащите красный маркер мышью
        </text>
      </svg>
    </div>
  );
}

function Tower({ x, topY }: { x: number; topY: number }) {
  const legs = 5;
  const lines: React.ReactNode[] = [];
  for (let i = 0; i < legs; i++) {
    const y1 = topY + ((GROUND_Y - topY) * i) / legs;
    const y2 = topY + ((GROUND_Y - topY) * (i + 1)) / legs;
    const w1 = 4 + (i * 6) / legs;
    const w2 = 4 + ((i + 1) * 6) / legs;
    lines.push(
      <line key={`l${i}`} x1={x - w1} y1={y1} x2={x - w2} y2={y2} stroke="#8fa3bf" />,
      <line key={`r${i}`} x1={x + w1} y1={y1} x2={x + w2} y2={y2} stroke="#8fa3bf" />,
      <line key={`c${i}`} x1={x - w1} y1={y1} x2={x + w2} y2={y1} stroke="#4d6a8f" />,
    );
  }
  return (
    <g>
      <line x1={x} y1={topY} x2={x} y2={GROUND_Y} stroke="#8fa3bf" strokeWidth={2} />
      {lines}
      <circle cx={x} cy={topY} r={4} fill="#38d996" />
    </g>
  );
}