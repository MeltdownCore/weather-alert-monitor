"""In-app alert toast that slides in from the right."""
from __future__ import annotations

import tkinter as tk

from .. import alert_text, i18n, theme
from ..utils import mix, truncate
from . import paint
from .anim import Anim
from .icons import draw_icon


class AlertToast(tk.Canvas):
    WIDTH = 380
    HEIGHT = 96

    def __init__(self, master, bg=None):
        bg = bg or theme.BG
        super().__init__(master, width=self.WIDTH, height=self.HEIGHT, bg=bg,
                         highlightthickness=0, bd=0)
        self.bg = bg
        self._anim = Anim(self)
        self.alert = None
        self.visible = False
        self.x_offset = self.WIDTH + 40
        self.bind("<Button-1>", self._clicked)
        self.configure(cursor="hand2")

    def show(self, alert, on_click=None):
        self.alert = alert
        self.on_click = on_click
        self._draw()
        self.visible = True
        self.place(relx=1.0, rely=1.0, anchor="se", x=-24 + self.x_offset, y=-24)
        try:
            self.tk.call("raise", self._w)
        except tk.TclError:
            pass
        from .. import theme
        if theme.reduce_motion():
            self._slide(0)
        else:
            start = self.x_offset
            self._anim.tween(420, lambda t: self._slide(start * (1 - t)))
        self.after(9000, self.hide)

    def _slide(self, offset):
        self.x_offset = offset
        self.place_configure(x=-24 + offset)

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        from .. import theme
        if theme.reduce_motion():
            self.place_forget()
            return
        start = self.x_offset
        self._anim.tween(300, lambda t: self._slide(start + (self.WIDTH + 40 - start) * t),
                         on_done=lambda: self.place_forget())

    def _clicked(self, _=None):
        if self.on_click:
            self.on_click()
        self.hide()

    def _draw(self):
        self.delete("all")
        w, h = self.WIDTH, self.HEIGHT
        alert = self.alert
        view = alert_text.localized(alert)
        color = theme.SEVERITY_COLOR.get(getattr(alert, "severity", "moderate"), theme.ACCENT)
        paint.round_rect(self, 0, 0, w, h, 16, fill=theme.BORDER, outline="")
        paint.round_rect(self, 1, 1, w - 1, h - 1, 15, fill=theme.CARD, outline="")
        paint.round_rect(self, 0, 0, 5, h, 0, fill=color, outline="")
        draw_icon(self, getattr(alert, "icon", "alert"), 32, 34, 20, color, 1.8)
        title = truncate(getattr(view, "title", "Weather alert"), 38)
        self.create_text(56, 24, text=title, anchor="w", font=theme.font(10, "bold"), fill=theme.TEXT)
        body = truncate(getattr(view, "headline", "") or "", 58)
        self.create_text(56, 46, text=body, anchor="w", font=theme.font(9), fill=theme.TEXT_SOFT)
        source = getattr(view, "source", "")
        self.create_text(56, 70, text=f"{source} · {i18n.t('toast.open_alerts')}", anchor="w",
                         font=theme.font(8), fill=theme.MUTED)
        draw_icon(self, "close", w - 22, 20, 12, theme.MUTED, 1.6)


class Banner(tk.Canvas):
    """Inline status/error banner."""

    def __init__(self, master, text="", kind="info", bg=None):
        bg = bg or theme.BG
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, height=38)
        self.text = text
        self.kind = kind
        self.bg = bg
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, text="", kind="info"):
        self.text = text
        self.kind = kind
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 10:
            return
        color = {"info": theme.ACCENT, "warn": theme.WARN, "error": theme.EXTREME,
                 "ok": theme.OK}.get(self.kind, theme.ACCENT)
        paint.round_rect(self, 0, 0, w, 36, 12, fill=mix(color, theme.CARD, 0.85), outline="")
        paint.round_rect(self, 0, 0, 4, 36, 2, fill=color, outline="")
        self.create_text(18, 18, text=self.text, anchor="w", font=theme.font(9), fill=color)
