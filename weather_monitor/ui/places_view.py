"""All places watch board: one card for every saved place."""
from __future__ import annotations

import tkinter as tk

from .. import i18n, theme
from ..utils import fmt_temp, mix, short_place
from .icons import draw_icon
from .widgets import PillButton, RoundCard, ScrollFrame, label


class PlacesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("places.title"), 16, "bold", theme.TEXT).pack(side="left")
        self.count_chip = label(head, "", 8, "bold", theme.ACCENT, bg=theme.BG)
        self.count_chip.pack(side="left", padx=10)
        PillButton(head, i18n.t("places.add"), command=lambda: self.app.go_to("settings"),
                   height=32, variant="ghost", icon="pin",
                   font=theme.font(8, "bold")).pack(side="right")

        self.scroll = ScrollFrame(self, bg=theme.BG)
        self.scroll.grid(row=1, column=0, sticky="nsew")
        self._shown = False

    def on_show(self):
        self._shown = True
        self.refresh_data()

    def on_hide(self):
        self._shown = False

    def on_place_changed(self):
        self.refresh_data()

    def refresh_data(self):
        for child in self.scroll.inner.winfo_children():
            child.destroy()
        places = self.app.settings.watch_places()
        active_key = self.app.settings.place_key(self.app.settings.place)
        self.count_chip.config(text=i18n.t("places.count", count=len(places)))
        if not places:
            label(self.scroll.inner, i18n.t("places.empty"), 10, fg=theme.MUTED,
                  bg=theme.BG).pack(anchor="w", pady=20)
            return
        for place in places:
            self._card(place, active_key)
        self.scroll.bind_children_wheel()
        self.after(30, self.scroll.bind_children_wheel)

    def _card(self, place, active_key):
        key = self.app.settings.place_key(place)
        active = key == active_key
        data = (self.app.place_data or {}).get(key) or {}
        weather = data.get("weather") or (self.app.weather if active else None) or {}
        cur = weather.get("current") or {}
        unit = self.app.settings.temp_unit()
        place_alerts = [a for a in (self.app.alerts or []) if a.extra.get("place_key") == key]
        top = place_alerts[0] if place_alerts else None

        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(0, 10))
        body = holder.body
        top_row = tk.Frame(body, bg=holder.fill)
        top_row.pack(fill="x")

        left = tk.Frame(top_row, bg=holder.fill)
        left.pack(side="left", fill="x", expand=True)
        names = tk.Frame(left, bg=holder.fill)
        names.pack(anchor="w")
        label(names, place.get("name") or "Place", 12, "bold", theme.TEXT,
              bg=holder.fill).pack(side="left")
        if active:
            label(names, i18n.t("places.active").upper(), 7, "bold", theme.OK,
                  bg=holder.fill).pack(side="left", padx=(8, 0))
        detail = ", ".join(p for p in (place.get("admin1"), place.get("country")) if p)
        if detail:
            label(left, detail, 8, fg=theme.MUTED, bg=holder.fill).pack(anchor="w", pady=(1, 0))

        temp = cur.get("temp")
        if temp is not None:
            temp_text = f"{fmt_temp(temp, unit)}°"
            label(left, temp_text, 18, "bold", theme.TEXT,
                  bg=holder.fill).pack(anchor="w", pady=(6, 0))
            cond = theme.condition_text(cur.get("code") or 0)
            label(left, cond, 9, fg=theme.TEXT_SOFT, bg=holder.fill).pack(anchor="w")
        else:
            label(left, i18n.t("places.no_data"), 9, fg=theme.MUTED,
                  bg=holder.fill).pack(anchor="w", pady=(8, 0))

        right = tk.Frame(top_row, bg=holder.fill)
        right.pack(side="right", anchor="n")
        if active:
            label(right, i18n.t("places.current"), 8, "bold", theme.OK,
                  bg=holder.fill).pack(anchor="e")
        else:
            PillButton(right, i18n.t("places.use"), command=lambda k=key: self.app.switch_place(k),
                       height=28, variant="primary",
                       font=theme.font(8, "bold")).pack(anchor="e")
            PillButton(right, i18n.t("places.travel"), command=lambda k=key: self.app.start_travel(k, 7),
                       height=26, variant="ghost",
                       font=theme.font(8, "bold")).pack(anchor="e", pady=(4, 0))

        if top:
            color = theme.SEVERITY_COLOR.get(top.severity, theme.WARN)
            alert_row = tk.Frame(body, bg=holder.fill)
            alert_row.pack(fill="x", pady=(8, 0))
            icon = tk.Canvas(alert_row, width=18, height=18, bg=holder.fill,
                             highlightthickness=0, bd=0)
            icon.pack(side="left")
            draw_icon(icon, top.icon, 9, 9, 15, color, 1.7)
            label(alert_row, f"{top.title} · {theme.SEVERITY_LABEL.get(top.severity, '')}",
                  9, "bold", color, bg=holder.fill).pack(side="left", padx=(6, 0))
            label(body, top.headline or "", 8, fg=theme.MUTED, bg=holder.fill,
                  wraplength=760, justify="left").pack(anchor="w", pady=(2, 0))
        else:
            ok_row = tk.Frame(body, bg=holder.fill)
            ok_row.pack(fill="x", pady=(8, 0))
            icon = tk.Canvas(ok_row, width=18, height=18, bg=holder.fill,
                             highlightthickness=0, bd=0)
            icon.pack(side="left")
            draw_icon(icon, "shield", 9, 9, 15, theme.OK, 1.7)
            label(ok_row, i18n.t("places.no_alert"), 9, fg=mix(theme.OK, theme.TEXT, 0.2),
                  bg=holder.fill).pack(side="left", padx=(6, 0))
