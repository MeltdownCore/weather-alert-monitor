"""Small always-on-top weather card."""
from __future__ import annotations

import tkinter as tk

from . import i18n, theme
from .ui import paint
from .ui.icons import draw_icon, set_window_icon
from .utils import fmt_temp, short_place


class MiniWindow(tk.Toplevel):
    W, H = 300, 112

    def __init__(self, app):
        super().__init__(app)
        set_window_icon(self)
        self.app = app
        self.overrideredirect(True)
        self.configure(bg=theme.BG)
        try:
            self.attributes("-topmost", True)
            self.attributes("-alpha", 0.97)
        except tk.TclError:
            pass
        mini = app.settings.get("mini", {}) or {}
        x, y = mini.get("x"), mini.get("y")
        if x is None or y is None:
            x = max(20, self.winfo_screenwidth() - self.W - 40)
            y = 60
        x = max(-self.W + 80, min(int(x), self.winfo_screenwidth() - 80))
        y = max(0, min(int(y), self.winfo_screenheight() - 80))
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.canvas = tk.Canvas(self, width=self.W, height=self.H, bg=theme.BG,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self._drag = None
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", lambda e: self.app.show_main())
        self.refresh()

    # ------------------------------------------------------------------ draw
    def refresh(self) -> None:
        self._draw()

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        w, h = self.W, self.H
        weather = self.app.weather or {}
        cur = weather.get("current") or {}
        place = self.app.settings.place
        unit = self.app.settings.temp_unit()
        color = theme.SEVERITY_COLOR.get(
            self.app.alerts[0].severity, theme.OK) if self.app.alerts else theme.OK
        paint.round_rect(c, 0, 0, w - 1, h - 1, 16, fill=theme.BORDER, outline="")
        paint.round_rect(c, 1, 1, w - 2, h - 2, 15, fill=theme.CARD, outline="")
        paint.round_rect(c, 1, 1, 5, h - 2, 3, fill=color, outline="")

        temp = fmt_temp(cur.get("temp"), unit)
        c.create_text(20, 30, text=temp, anchor="w", font=theme.font(26, "bold"),
                      fill=theme.TEXT)
        tw = 24 + (len(temp) * 15 if len(temp) > 3 else 34)
        c.create_text(tw, 32, text="°" + ("F" if unit == "f" else "C"), anchor="w",
                      font=theme.font(10, "bold"), fill=theme.MUTED)
        condition = theme.condition_text(cur.get("code")) if cur else i18n.t("mini.waiting")
        c.create_text(20, 67, text=condition, anchor="w", font=theme.font(10, "bold"),
                      fill=theme.TEXT_SOFT, width=w - 120)
        checked = self.app._checked_text() if hasattr(self.app, "_checked_text") else ""
        place_line = short_place(place) if place.get("name") else i18n.t("mini.no_location")
        if checked:
            place_line += " · " + i18n.t("mini.checked", time=checked)
        c.create_text(20, 89, text=place_line,
                      anchor="w", font=theme.font(8), fill=theme.MUTED, width=w - 40)

        alerts = len(self.app.alerts)
        chip = f"{alerts}" if alerts else "OK"
        cc = theme.EXTREME if alerts else theme.OK
        paint.round_rect(c, w - 78, 22, w - 22, 48, 13,
                         fill=theme.mix(cc, theme.CARD, 0.82), outline="")
        c.create_text(w - 50, 36, text=chip, font=theme.font(9, "bold"), fill=cc)
        draw_icon(c, "bell" if alerts else "shield", w - 92, 36, 13, cc, 1.5)
        draw_icon(c, "close", w - 22, 12, 10, theme.MUTED, 1.4)
        if self.app.status == "paused":
            c.create_text(w - 50, 62, text=i18n.t("mini.paused"), anchor="e",
                          font=theme.font(7, "bold"),
                          fill=theme.WARN)

    # ------------------------------------------------------------------ events
    def _press(self, event) -> None:
        if event.x > self.W - 30 and event.y < 26:
            self.close()
            return
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _move(self, event) -> None:
        if not self._drag:
            return
        dx, dy = self._drag
        self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _release(self, _event=None) -> None:
        if self._drag:
            self.app.settings.set("mini", {"on": True, "x": self.winfo_x(),
                                           "y": self.winfo_y()})
            self.app.settings.save()
        self._drag = None

    def close(self) -> None:
        """The user closed the card: remember that it must stay closed."""
        self.app.settings.set("mini", {"on": False, "x": self.winfo_x(),
                                       "y": self.winfo_y()})
        self.app.settings.save()
        self.hide()

    def hide(self) -> None:
        """Remove the card for this session without changing the saved choice."""
        self.app.mini = None
        try:
            self.destroy()
        except tk.TclError:
            pass
