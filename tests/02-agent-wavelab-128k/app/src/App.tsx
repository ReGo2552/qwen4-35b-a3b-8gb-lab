import { useState } from "react";
import { WaveModule } from "./modules/WaveModule";
import { RadioModule } from "./modules/RadioModule";
import { ModulationModule } from "./modules/ModulationModule";
import { LineModule } from "./modules/LineModule";
import { FiberModule } from "./modules/FiberModule";
import { MissionsModule } from "./modules/MissionsModule";

/** Реестр модулей Portal: id, заголовок навигации, элемент. */
const MODULES: { id: string; title: string; element: React.ReactNode }[] = [
  { id: "waves", title: "0 · Природа волн", element: <WaveModule /> },
  { id: "radio", title: "1 · Радиолиния и зоны Френеля", element: <RadioModule /> },
  { id: "modulation", title: "2 · Модуляция и предел Шеннона", element: <ModulationModule /> },
  { id: "line", title: "3 · Линии передачи и КСВ", element: <LineModule /> },
  { id: "fiber", title: "4 · Оптоволокно", element: <FiberModule /> },
  { id: "missions", title: "5 · Инженерные миссии", element: <MissionsModule /> },
];

export default function App() {
  const [activeId, setActiveId] = useState(MODULES[0]!.id);
  const active = MODULES.find((m) => m.id === activeId) ?? MODULES[0]!;

  return (
    <>
      <header className="app-header">
        <h1>
          Wave<span>Lab</span>
        </h1>
        <span className="subtitle">
          Интерактивная лаборатория проводной, оптической и радиосвязи
        </span>
      </header>
      <nav className="nav" aria-label="Модули">
        {MODULES.map((m) => (
          <button
            key={m.id}
            type="button"
            className={m.id === activeId ? "active" : ""}
            onClick={() => setActiveId(m.id)}
          >
            {m.title}
          </button>
        ))}
      </nav>
      <main className="app-main">{active.element}</main>
    </>
  );
}