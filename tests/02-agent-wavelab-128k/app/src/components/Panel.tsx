import { useState, type ReactNode } from "react";

interface TelemetryRow {
  label: string;
  value: string;
  /** "ok" | "warn" | "bad" | undefined — цвет акцента. */
  tone?: "ok" | "warn" | "bad";
}

/** Таблица телеметрии в стиле измерительного прибора. */
export function Telemetry({ rows, title = "Телеметрия" }: { rows: TelemetryRow[]; title?: string }) {
  return (
    <div className="telemetry">
      <div className="telemetry-title">{title}</div>
      <table>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <td className="tm-label">{r.label}</td>
              <td className={`tm-value${r.tone ? ` tone-${r.tone}` : ""}`}>{r.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Кнопки пресетов. */
export function PresetBar<T>({
  presets,
  active,
  onPick,
}: {
  presets: { id: string; label: string; value: T }[];
  active?: string;
  onPick: (v: T) => void;
}) {
  return (
    <div className="preset-bar">
      <span className="preset-caption">Пресеты:</span>
      {presets.map((p) => (
        <button
          key={p.id}
          type="button"
          className={`preset-btn${active === p.id ? " active" : ""}`}
          onClick={() => onPick(p.value)}
        >
          {p.label}
        </button>
      ))}
    </div>
  );
}

/** Переключение «Теория / Лаборатория». */
export function ModuleTabs({
  theory,
  lab,
}: {
  theory: ReactNode;
  lab: ReactNode;
}) {
  const [tab, setTab] = useState<"theory" | "lab">("lab");
  return (
    <div className="module">
      <div className="tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "theory"}
          className={`tab${tab === "theory" ? " active" : ""}`}
          onClick={() => setTab("theory")}
        >
          Теория
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "lab"}
          className={`tab${tab === "lab" ? " active" : ""}`}
          onClick={() => setTab("lab")}
        >
          Лаборатория
        </button>
      </div>
      {tab === "theory" ? <div className="theory-panel">{theory}</div> : lab}
    </div>
  );
}

/** Блок формулы: код + расшифровка каждой переменной. */
export function Formula({ expr, vars }: { expr: string; vars: { sym: string; text: string }[] }) {
  return (
    <div className="formula">
      <code>{expr}</code>
      <ul>
        {vars.map((v) => (
          <li key={v.sym}>
            <b>{v.sym}</b> — {v.text}
          </li>
        ))}
      </ul>
    </div>
  );
}