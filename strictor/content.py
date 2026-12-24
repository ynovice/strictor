"""Stoic quotes and overlay assets."""

from __future__ import annotations

import secrets
import sys
from pathlib import Path
from typing import Any

# A quote is (text, author).
QUOTES: list[dict[str, str]] = [
    {"text": "У тебя есть власть над своим умом, а не над внешними событиями. Осознай это — и обретёшь силу.", "author": "Марк Аврелий"},
    {"text": "Не позволяй себе тратить остаток жизни на мысли о других людях, если это не служит общему благу.", "author": "Марк Аврелий"},
    {"text": "Лучший способ отомстить обидчику — не уподобляться ему.", "author": "Марк Аврелий"},
    {"text": "Ограничь себя настоящим моментом.", "author": "Марк Аврелий"},
    {"text": "Наша жизнь есть то, что мы делаем из неё.", "author": "Марк Аврелий"},
    {"text": "Если что-то кажется тебе непосильным, не спеши считать его невозможным для человека.", "author": "Марк Аврелий"},
    {"text": "Совершенство характера в том, чтобы проживать каждый день как последний: без исступления, без оцепенения, без притворства.", "author": "Марк Аврелий"},
    {"text": "Пока мы откладываем жизнь, она проходит.", "author": "Сенека"},
    {"text": "Не потому мы не решаемся, что трудно; трудно потому, что мы не решаемся.", "author": "Сенека"},
    {"text": "Кто не знает, в какую гавань плывёт, для того нет попутного ветра.", "author": "Сенека"},
    {"text": "Мы страдаем чаще в воображении, чем в действительности.", "author": "Сенека"},
    {"text": "Часть исцеления — желание исцелиться.", "author": "Сенека"},
    {"text": "Ничто не принадлежит нам так безраздельно, как наше время.", "author": "Сенека"},
    {"text": "Важно не то, как долго, а то, насколько хорошо ты прожил.", "author": "Сенека"},
    {"text": "Величайшее препятствие для жизни — ожидание, которое зависит от завтрашнего дня и теряет сегодняшний.", "author": "Сенека"},
    {"text": "Если хочешь быть свободным, не желай того, что зависит от других.", "author": "Сенека"},
    {"text": "Сначала скажи себе, кем ты хочешь быть; потом делай то, что должен.", "author": "Эпиктет"},
    {"text": "Не события расстраивают людей, а их мнение о событиях.", "author": "Эпиктет"},
    {"text": "Никто не свободен, кто не властен над собой.", "author": "Эпиктет"},
    {"text": "Требуется немало времени, чтобы овладеть собой, и ещё больше — чтобы исправить дурные привычки.", "author": "Эпиктет"},
    {"text": "Не объясняй свою философию словами. Воплощай её в жизнь.", "author": "Эпиктет"},
    {"text": "Свободен тот, кто живёт так, как хочет, кого нельзя принудить, кому ничто не мешает.", "author": "Эпиктет"},
    {"text": "Мы упражняемся в добродетели не для того, чтобы казаться хорошими, а чтобы быть ими.", "author": "Мусоний Руф"},
    {"text": "Я начинаю считать себя стариком, когда начинаю откладывать дела на завтра.", "author": "Катон Младший"},
    {"text": "Веди меня, судьба, к тому пределу, который ты мне назначил.", "author": "Клеанф"},
    {"text": "Ты должен быть не тем, кем хочешь казаться, а тем, кто ты есть.", "author": "Эпиктет"},
]


def assets_dir() -> Path:
    """Directory that contains the `images/` folder with statue pictures."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(getattr(sys, "_MEIPASS"))
        cand = base / "assets"
        if cand.exists():
            return cand
    here = Path(__file__).resolve().parent.parent
    return here / "assets"


def statue_images() -> list[Path]:
    d = assets_dir() / "images"
    if not d.exists():
        return []
    return sorted([p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")])


def pick_quote(min_chars: int = 30, max_chars: int = 190, rng: Any = None, exclude: str | None = None) -> dict[str, str]:
    rng = rng or secrets.SystemRandom()
    pool = [q for q in QUOTES if min_chars <= len(q["text"]) <= max_chars]
    if exclude:
        pool2 = [q for q in pool if q["text"] != exclude]
        if pool2:
            pool = pool2
    if not pool:
        pool = list(QUOTES)
    return dict(rng.choice(pool))


def pick_image(rng: Any = None) -> Path | None:
    rng = rng or secrets.SystemRandom()
    imgs = statue_images()
    if not imgs:
        return None
    return rng.choice(imgs)
