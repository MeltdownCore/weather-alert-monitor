"""Ask whether the app should stay in the system tray or quit."""
from __future__ import annotations

import tkinter as tk

from .. import i18n, theme
from . import paint
from .icons import draw_icon, set_window_icon
from .widgets import PillButton


class CloseDialog(tk.Toplevel):
    """Modal question with Send to tray, Close app and Cancel."""

    def __init__(self, app, on_choice):
        super().__init__(app)
        set_window_icon(self)
        self.app = app
        self.on_choice = on_choice
        self._done = False
        self.title(i18n.t("close.title"))
        self.configure(bg=theme.BG)
        self.resizable(False, False)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._choose("tray"))

        wrap = tk.Frame(self, bg=theme.BG, padx=22, pady=18)
        wrap.pack(fill="both", expand=True)

        head = tk.Frame(wrap, bg=theme.BG)
        head.pack(fill="x")
        badge = tk.Canvas(head, width=42, height=42, bg=theme.BG, highlightthickness=0, bd=0)
        badge.pack(side="left", anchor="n")
        paint.round_rect(badge, 0, 0, 42, 42, 13,
                         fill=theme.mix(theme.ACCENT, theme.BG, 0.82), outline="")
        draw_icon(badge, "sun", 21, 21, 23, theme.ACCENT, 2.0)
        self.title_label = tk.Label(head, text=i18n.t("close.title"),
                                    font=theme.font(12, "bold"), fg=theme.TEXT,
                                    bg=theme.BG, anchor="w", justify="left")
        self.title_label.pack(side="left", padx=(12, 0), anchor="n", pady=(1, 0))
        self.body_label = tk.Label(wrap, text=i18n.t("close.body"), font=theme.font(9),
                                   fg=theme.MUTED, bg=theme.BG, justify="left", anchor="w")
        self.body_label.pack(fill="x", anchor="w", pady=(12, 0))

        note = tk.Frame(wrap, bg=theme.CARD)
        note.pack(fill="x", pady=(12, 0))
        note_label = tk.Label(note, text=i18n.t("close.note"), font=theme.font(8),
                              fg=theme.TEXT_SOFT, bg=theme.CARD, anchor="w",
                              justify="left")
        note_label.pack(fill="x", padx=12, pady=8)

        buttons = tk.Frame(wrap, bg=theme.BG)
        buttons.pack(fill="x", pady=(16, 0))
        self.tray_btn = PillButton(buttons, i18n.t("close.tray"),
                                   command=lambda: self._choose("tray"), height=36,
                                   variant="primary", font=theme.font(9, "bold"))
        self.tray_btn.pack(side="right")
        self.close_btn = PillButton(buttons, i18n.t("close.close"),
                                    command=lambda: self._choose("close"), height=36,
                                    variant="soft", font=theme.font(9, "bold"))
        self.close_btn.pack(side="right", padx=(0, 8))
        self.cancel_btn = PillButton(buttons, i18n.t("common.cancel"), command=self._cancel,
                                     height=36, variant="ghost", font=theme.font(9))
        self.cancel_btn.pack(side="left")

        self.update_idletasks()
        width = max(480, buttons.winfo_reqwidth() + 48)
        inner = width - 48
        self.title_label.configure(wraplength=inner - 54)
        self.body_label.configure(wraplength=inner)
        note_label.configure(wraplength=inner - 24)
        self.update_idletasks()
        height = max(190, wrap.winfo_reqheight())
        sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
        x = app.winfo_rootx() + (app.winfo_width() - width) // 2
        y = app.winfo_rooty() + (app.winfo_height() - height) // 2
        x = max(0, min(x, sw - width))
        y = max(0, min(y, sh - height))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.update_idletasks()
        self._grab()
        self._jobs = [self.after(20, self._grab), self.after(60, self._focus_default)]

    def _grab(self):
        if self._done:
            return
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _focus_default(self):
        try:
            self.tray_btn.focus_set()
        except tk.TclError:
            pass

    def _choose(self, choice):
        if self._done:
            return
        self._done = True
        self._release()
        callback = self.on_choice
        if callback is not None:
            self.app.after(0, lambda: callback(choice))

    def _cancel(self):
        self._choose("cancel")

    def dismiss(self):
        """Close the dialog without a callback, for example while the app quits."""
        if self._done:
            return
        self._done = True
        self._release()

    def _release(self):
        for job in getattr(self, "_jobs", ()):
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
        self._jobs = []
        try:
            self.grab_release()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass
