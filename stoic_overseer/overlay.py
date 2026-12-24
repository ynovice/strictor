"""Fullscreen stoppage overlay (the only graphical element of Stoic Overseer)."""

from __future__ import annotations

import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageEnhance, ImageTk

from .content import pick_image, pick_quote
from .presentation import CATEGORY_LABELS, decision_reason
from .runtime_win import get_monitors, is_browser_process

BG = "#0f0e0c"
BG_RGB = (15, 14, 12)
TEXT = "#f1e9da"
MUTED = "#a69c8c"
DIM = "#756c5f"
GOLD = "#c9a45c"
GOLD_BRIGHT = "#e3c07b"
PANEL = "#1c1915"


def _compose_background(image_path: Path | None, width: int, height: int) -> Image.Image:
    result = Image.new("RGB", (width, height), BG_RGB)
    if image_path is None or not image_path.exists():
        return result
    try:
        src = Image.open(image_path).convert("RGB")
    except Exception:
        return result
    panel_w = int(width * 0.455)
    fade_w = max(24, int(width * 0.065))
    target_w = panel_w + fade_w
    sw, sh = src.size
    scale = max(target_w / sw, height / sh)
    nw, nh = max(target_w, int(sw * scale + 0.5)), max(height, int(sh * scale + 0.5))
    src = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - target_w) // 2)
    top = max(0, (nh - height) // 2)
    crop = src.crop((left, top, left + target_w, top + height))
    crop = ImageEnhance.Brightness(crop).enhance(0.94)
    crop = ImageEnhance.Contrast(crop).enhance(1.04)
    result.paste(crop, (0, 0))
    bg_strip = Image.new("RGB", (1, height), BG_RGB)
    for x in range(fade_w):
        alpha = 1.0 - (x / float(fade_w))
        col = crop.crop((panel_w + x, 0, panel_w + x + 1, height))
        # blend toward the dark background as we move right
        blended = Image.blend(bg_strip, col, alpha * alpha)
        result.paste(blended, (panel_w + x, 0))
    return result


class _FlatButton:
    def __init__(self, parent: tk.Misc, text: str, command: Callable[[], None], primary: bool, font_px: int):
        self.text = text
        self.command = command
        self.primary = primary
        self.enabled = False
        self.label = tk.Label(
            parent, text=text, font=("Segoe UI", -font_px, "bold"), bd=0, padx=int(font_px * 1.35), pady=int(font_px * 0.85),
            bg=PANEL, fg=DIM, cursor="arrow",
        )
        self.label.bind("<Button-1>", self._on_click)
        self.label.bind("<Enter>", self._on_enter)
        self.label.bind("<Leave>", self._on_leave)
        self._style()

    def _style(self, hover: bool = False) -> None:
        if not self.enabled:
            self.label.configure(bg="#26221c" if self.primary else "#181613", fg="#7d7365", cursor="arrow")
            return
        if self.primary:
            self.label.configure(bg="#f0d08a" if hover else GOLD_BRIGHT, fg="#15120e", cursor="hand2")
        else:
            self.label.configure(bg="#3a342b" if hover else "#2c2720", fg=TEXT, cursor="hand2")

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._style()

    def _on_click(self, _event: Any) -> None:
        if self.enabled:
            self.command()

    def _on_enter(self, _event: Any) -> None:
        if self.enabled:
            self._style(hover=True)

    def _on_leave(self, _event: Any) -> None:
        self._style(hover=False)


class OverlayController:
    """Owns all overlay windows. Must be created and closed in the Tk main thread."""

    def __init__(self, root: tk.Misc, config: dict[str, Any], request: dict[str, Any], on_action: Callable[[str], None]):
        self.root = root
        self.config = config
        self.req = request
        self.on_action = on_action
        self.windows: list[tk.Toplevel] = []
        self.secondaries: list[tk.Toplevel] = []
        self.primary: tk.Toplevel | None = None
        self._refs: list[Any] = []
        self._after_ids: list[str] = []
        self._buttons: dict[str, _FlatButton] = {}
        self._closed = False
        self._acting = False
        self._lock_start = time.monotonic()
        self._lock_seconds = float(config.get("overlay", {}).get("lock_seconds", 5))
        self._default_action = "kill" if config.get("overlay", {}).get("terminate_by_default", True) else "minimize"
        win_info = request.get("window") or {}
        self._kill_label = "ЗАКРЫТЬ ВКЛАДКУ" if is_browser_process(str(win_info.get("process") or "")) else "ЗАВЕРШИТЬ ПРОЦЕСС"
        self._hint: tk.Label | None = None
        self._offline = bool(request.get("offline"))
        self.quote = pick_quote(
            int(config.get("confirmation", {}).get("quote_min_chars", 30)),
            int(config.get("confirmation", {}).get("quote_max_chars", 180)),
        )
        self._build()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        monitors = get_monitors()
        primary_mon = monitors[0] if monitors else {"x": 0, "y": 0, "w": 1920, "h": 1080, "primary": True}
        for idx, mon in enumerate(monitors):
            win = tk.Toplevel(self.root)
            self.windows.append(win)
            win.overrideredirect(True)
            win.configure(bg=BG)
            win.geometry(f"{mon['w']}x{mon['h']}+{mon['x']}+{mon['y']}")
            try:
                win.attributes("-topmost", True)
            except tk.TclError:
                pass
            win.protocol("WM_DELETE_WINDOW", lambda: None)
            for seq in ("<Escape>", "<Alt-F4>"):
                win.bind(seq, lambda _e: "break")
            if idx == 0:
                self.primary = win
                self._build_primary(win, mon)
            else:
                self._build_secondary(win, mon)
                self.secondaries.append(win)
        if self.primary is not None:
            p = self.primary
            p.bind("<Return>", self._on_enter_key)
            p.bind("<KP_Enter>", self._on_enter_key)
            p.lift()
            try:
                p.focus_force()
            except tk.TclError:
                pass
            self._schedule(120, self._early_focus)
            self._schedule(400, self._reassert)
            self._schedule(100, self._tick_lock)
        self._update_buttons()

    def _early_focus(self) -> None:
        if self._closed or self.primary is None:
            return
        try:
            self.primary.lift()
            self.primary.focus_force()
        except tk.TclError:
            pass

    def _build_primary(self, win: tk.Toplevel, mon: dict[str, Any]) -> None:
        W, H = int(mon["w"]), int(mon["h"])
        canvas = tk.Canvas(win, width=W, height=H, bg=BG, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        img_path = pick_image()
        bg_img = _compose_background(img_path, W, H)
        photo = ImageTk.PhotoImage(bg_img)
        self._refs.append(photo)
        canvas.create_image(0, 0, anchor="nw", image=photo)

        content_x = int(W * 0.47)
        content_w = W - content_x
        padx = int(W * 0.04)
        wrap = max(320, content_w - 2 * padx)
        top_pad = int(H * 0.105)
        frame = tk.Frame(win, bg=BG, width=content_w, height=H)
        frame.place(x=content_x, y=0, width=content_w, height=H)
        frame.pack_propagate(False)

        top = tk.Frame(frame, bg=BG)
        top.pack(fill="x", padx=padx, pady=(top_pad, 0))
        kicker = "STOIC OVERSEER  /  СВЯЗЬ С ИИ НАРУШЕНА" if self._offline else "STOIC OVERSEER  /  МОМЕНТ ЯСНОСТИ"
        tk.Label(top, text=kicker, font=("Segoe UI", -max(11, int(H * 0.0125)), "bold"), fg=GOLD, bg=BG, anchor="w", justify="left").pack(anchor="w")

        win_info = self.req.get("window") or {}
        verdict = self.req.get("verdict") or {}
        decision = self.req.get("decision") or {}
        cat_label = CATEGORY_LABELS.get(str(verdict.get("category") or ""), "Нарушение")
        title = str(win_info.get("title") or "").strip()
        if len(title) > 86:
            title = title[:84].rstrip() + "…"
        app = str(win_info.get("process") or "")
        if self._offline:
            context = f"{app} — «{title}»" if title else "Проверка активности невозможна"
        else:
            context = f"{cat_label.upper()}  ·  {app}" + (f" — «{title}»" if title else "")
        tk.Label(top, text=context, font=("Segoe UI", -max(12, int(H * 0.0145))), fg=MUTED, bg=BG, anchor="w", justify="left", wraplength=wrap).pack(anchor="w", pady=(int(H * 0.022), 0))

        qlen = len(self.quote["text"])
        if qlen > 165:
            qpx = int(H * 0.036)
        elif qlen > 110:
            qpx = int(H * 0.041)
        else:
            qpx = int(H * 0.046)
        qpx = max(22, qpx)
        tk.Label(
            top, text="«" + self.quote["text"] + "»", font=("Georgia", -qpx, "italic"), fg=TEXT, bg=BG,
            anchor="w", justify="left", wraplength=wrap,
        ).pack(anchor="w", pady=(int(H * 0.045), 0))
        tk.Label(
            top, text="— " + self.quote["author"].upper(), font=("Segoe UI", -max(12, int(H * 0.0165)), "bold"),
            fg=GOLD, bg=BG, anchor="w", justify="left",
        ).pack(anchor="w", pady=(int(H * 0.032), 0))
        div = tk.Frame(top, bg=GOLD, width=72, height=2)
        div.pack(anchor="w", pady=(int(H * 0.03), int(H * 0.024)))
        reason = decision_reason(decision)
        tk.Label(
            top, text=reason, font=("Segoe UI", -max(12, int(H * 0.0155))), fg="#d7cdbb", bg=BG,
            anchor="w", justify="left", wraplength=wrap,
        ).pack(anchor="w")

        bottom = tk.Frame(frame, bg=BG)
        bottom.place(x=padx, rely=1.0, y=-int(H * 0.055), anchor="sw", width=wrap)
        self._hint = tk.Label(bottom, text="", font=("Segoe UI", -max(11, int(H * 0.0135))), fg=MUTED, bg=BG, anchor="w", justify="left")
        self._hint.pack(anchor="w", pady=(0, int(H * 0.016)))
        row = tk.Frame(bottom, bg=BG)
        row.pack(anchor="w")
        btn_px = max(13, int(H * 0.0165))

        def kill_cb() -> None:
            self._act("kill")

        def min_cb() -> None:
            self._act("minimize")

        if self._default_action == "kill":
            b_primary = _FlatButton(row, self._kill_label, kill_cb, True, btn_px)
            b_secondary = _FlatButton(row, "СВЕРНУТЬ", min_cb, False, btn_px)
        else:
            b_primary = _FlatButton(row, "СВЕРНУТЬ", min_cb, True, btn_px)
            b_secondary = _FlatButton(row, self._kill_label, kill_cb, False, btn_px)
        b_primary.label.pack(side="left")
        b_secondary.label.pack(side="left", padx=(int(W * 0.012), 0))
        self._buttons = {"kill": b_primary if self._default_action == "kill" else b_secondary,
                         "minimize": b_secondary if self._default_action == "kill" else b_primary}
        footer = tk.Label(
            frame, text=f"Нарушение зафиксировано · {datetime.now().strftime('%d.%m.%Y %H:%M')} · Stoic Overseer",
            font=("Segoe UI", -max(10, int(H * 0.0115))), fg=DIM, bg=BG, anchor="w",
        )
        footer.place(x=padx, rely=1.0, y=-int(H * 0.028), anchor="sw")

    def _build_secondary(self, win: tk.Toplevel, mon: dict[str, Any]) -> None:
        W, H = int(mon["w"]), int(mon["h"])
        wrap = tk.Frame(win, bg=BG)
        wrap.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(wrap, text="ВЕРНИСЬ К РАБОТЕ", font=("Georgia", -max(28, int(H * 0.055)), "bold"), fg=GOLD, bg=BG).pack()
        tk.Label(wrap, text=f"«{self.quote['text']}»\n— {self.quote['author']}", font=("Georgia", -max(16, int(H * 0.026)), "italic"),
                 fg=TEXT, bg=BG, wraplength=int(W * 0.7), justify="center").pack(pady=(int(H * 0.035), 0))

    # ------------------------------------------------------------- behaviour
    def _schedule(self, ms: int, fn: Callable[[], None]) -> None:
        if self._closed:
            return
        try:
            self._after_ids.append(self.primary.after(ms, fn) if self.primary is not None else "")
        except tk.TclError:
            pass

    def _tick_lock(self) -> None:
        if self._closed or self._hint is None:
            return
        elapsed = time.monotonic() - self._lock_start
        left = max(0, int(self._lock_seconds - elapsed + 0.999))
        if left > 0:
            self._update_buttons()
            self._hint.configure(text=f"Кнопки станут активны через {left} с")
        else:
            self._update_buttons()
            default_name = self._kill_label.capitalize() if self._default_action == "kill" else "Свернуть"
            self._hint.configure(text=f"Enter — действие по умолчанию: {default_name}")
        self._schedule(200, self._tick_lock)

    def _lock_remaining(self) -> float:
        return max(0.0, self._lock_seconds - (time.monotonic() - self._lock_start))

    def _update_buttons(self) -> None:
        unlocked = self._lock_remaining() <= 0
        for b in self._buttons.values():
            if b.enabled != unlocked:
                b.set_enabled(unlocked)

    def _reassert(self) -> None:
        if self._closed:
            return
        for w in self.windows:
            try:
                if w.winfo_exists():
                    w.lift()
                    w.attributes("-topmost", True)
            except tk.TclError:
                pass
        if self.primary is not None:
            try:
                self.primary.focus_force()
            except tk.TclError:
                pass
        self._schedule(400, self._reassert)

    def _on_enter_key(self, _event: Any = None) -> str:
        if self._lock_remaining() <= 0:
            self._act(self._default_action)
        return "break"

    def _act(self, action: str) -> None:
        if self._closed or self._acting:
            return
        if self._lock_remaining() > 0:
            return
        self._acting = True
        try:
            self.on_action(action)
        except Exception:
            self._acting = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for w in self.windows:
            try:
                w.destroy()
            except tk.TclError:
                pass
        self.windows.clear()
        self.secondaries.clear()
        self.primary = None
