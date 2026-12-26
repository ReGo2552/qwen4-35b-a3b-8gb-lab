"""Общие константы, пути и классификаторы для пайплайна F1-анализа."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "f1db.db"
OUT_DIR = ROOT / "output"
METRICS_DIR = OUT_DIR / "metrics"
CHARTS_DIR = OUT_DIR / "charts"
DASHBOARD_PATH = OUT_DIR / "dashboard.html"

# Эпохи для сравнительного анализа
ERAS = [
    (1950, 1979, "1950–1979"),
    (1980, 2009, "1980–2009"),
    (2010, 2026, "2010–2026"),
]

# Единая палитра эпох для графиков и дашборда
ERA_COLORS = {"1950–1979": "#8c564b", "1980–2009": "#1f77b4",
              "2010–2026": "#d62728"}

# Современная шкала очков (с 2010 г.): 25-18-15-12-10-8-6-4-2-1
MODERN_POINTS = {1: 25, 2: 18, 3: 15, 4: 12, 5: 10, 6: 8, 7: 6, 8: 4, 9: 2, 10: 1}

# Минимальный порог совместных гонок для пары «пилот–напарник» в итеративном рейтинге
H2H_MIN_SHARED_RACES = 10
# Минимум фактических стартов пилота (с позицией), чтобы он попадал в рейтинг
# превосходства над напарниками. Отсекает разовых специалистов (в первую очередь
# Indy 500 1950–1960 с иной стартовой решёткой) и даёт статистически значимую выборку.
H2H_MIN_DRIVER_STARTS = 50
# Порог стартов для сравнения win-rate между эпохами
CAREER_MIN_STARTS = 100
# Минимум гонок на трассе для статистики по стартовым позициям победителя
CIRCUIT_MIN_RACES = 15
# Минимум гонок для индивидуальной статистики «квалификация vs гонка»
DRIVER_MIN_STARTS = 100

# Классификация причин сходов (race_reason_retired) на категории.
# Возвращает: 'mechanical' | 'accident' | 'other'
_ACCIDENT_PATTERNS = (
    "accident", "collision", "spun", "spin", "crash", "contact",
    "caused collision", "overturn", "rolled", "fire", "fatal",
)
# Травмы, дисквалификации, Procedural-причины — не «механика» и не «авария в гонке»
_OTHER_PATTERNS = (
    "injur", "unwell", "illness", "unfit",
    "withdrew", "retirement", "reserve", "practice only", "money",
    "illegal", "ignored", "dispute", "sample", "scrutineering",
    "car raced by", "seized", "assistance", "misled",
    "safety concern", "black flag", "red light", "blue flag", "yellow flag",
    "starting procedure", "grid formation", "pit stop issue",
    "weight", "skid block", "not ready", "unraceworthy", "camera",
    "stalled", "too slowly", "stop-go", "penalty", "tyre shortage",
    "tyre dispute", "wrong tyres", "fuel sample",
)


def classify_retirement(reason):
    """Классифицирует причину схода: 'mechanical' | 'accident' | 'other'.

    None/NaN -> None (гонщик не сошёл).
    """
    if reason is None or isinstance(reason, float):
        return None
    r = str(reason).lower()
    if any(p in r for p in _OTHER_PATTERNS):
        return "other"
    if any(p in r for p in _ACCIDENT_PATTERNS):
        return "accident"
    return "mechanical"


def era_label(year):
    for lo, hi, label in ERAS:
        if lo <= year <= hi:
            return label
    return None