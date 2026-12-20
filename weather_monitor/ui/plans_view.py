"""Plans page: event weather watch with a simple local event list."""
from __future__ import annotations

import tkinter as tk
from datetime import date, timedelta

from .. import events, i18n, theme
from ..utils import mix
from .widgets import PillButton, RoundCard, ScrollFrame, label


class PlansPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._places = []

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("plans.title"), 16, "bold", theme.TEXT).pack(side="left")
        label(head, i18n.t("plans.note"), 8, fg=theme.MUTED, bg=theme.BG).pack(side="left", padx=12)

        scroll = ScrollFrame(self, bg=theme.BG)
        scroll.grid(row=1, column=0, sticky="nsew")
        self.scroll = scroll
        wrap = scroll.inner

        form = RoundCard(wrap, radius=16, pad=14)
        form.pack(fill="x", pady=(0, 12))
        body = form.body
        label(body, i18n.t("plans.add_title"), 9, "bold", theme.MUTED,
              bg=form.fill).pack(anchor="w", pady=(0, 6))

        row1 = tk.Frame(body, bg=form.fill)
        row1.pack(fill="x", pady=3)
        label(row1, i18n.t("plans.name"), 8, fg=theme.MUTED,
              bg=form.fill).pack(side="left")
        self.name_var = tk.StringVar()
        self.name_entry = self._entry(row1, self.name_var, width=24)
        self.name_entry.pack(side="left", padx=(8, 14))

        label(row1, i18n.t("plans.place"), 8, fg=theme.MUTED,
              bg=form.fill).pack(side="left")
        self.place_var = tk.StringVar(value="")
        self.place_menu = tk.OptionMenu(row1, self.place_var, "")
        self.place_menu.configure(bg=theme.CARD_HI, fg=theme.TEXT, activebackground=theme.ACCENT,
                                  activeforeground=theme.ON_ACCENT, highlightthickness=0, bd=0,
                                  font=theme.font(8), width=22, anchor="w")
        self.place_menu["menu"].configure(bg=theme.CARD_HI, fg=theme.TEXT, font=theme.font(8))
        self.place_menu.pack(side="left", padx=(8, 0))

        row2 = tk.Frame(body, bg=form.fill)
        row2.pack(fill="x", pady=3)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.date_var = tk.StringVar(value=tomorrow)
        self.start_var = tk.StringVar(value="10:00")
        self.end_var = tk.StringVar(value="12:00")
        for title, var, width in ((i18n.t("plans.date"), self.date_var, 12),
                                  (i18n.t("plans.start"), self.start_var, 7),
                                  (i18n.t("plans.end"), self.end_var, 7)):
            label(row2, title, 8, fg=theme.MUTED, bg=form.fill).pack(side="left")
            self._entry(row2, var, width=width).pack(side="left", padx=(6, 12))
        PillButton(row2, i18n.t("plans.add"), command=self._add, height=30,
                   variant="primary", font=theme.font(8, "bold")).pack(side="right")
        self.note = label(body, "", 8, fg=theme.WARN, bg=form.fill)
        self.note.pack(anchor="w", pady=(4, 0))
        self.list_box = tk.Frame(wrap, bg=theme.BG)
        self.list_box.pack(fill="x")
        self._shown = False

    @staticmethod
    def _entry(parent, var, width=16):
        return tk.Entry(parent, textvariable=var, width=width, bg=theme.CARD_HI,
                        fg=theme.TEXT, insertbackground=theme.ACCENT, relief="flat",
                        highlightthickness=1, highlightbackground=theme.BORDER,
                        highlightcolor=theme.ACCENT, font=theme.font(9))

    def on_show(self):
        self._shown = True
        self.refresh_data()

    def on_hide(self):
        self._shown = False

    def on_place_changed(self):
        self.refresh_data()

    def _fill_places(self):
        places = self.app.settings.watch_places()
        self._places = places
        labels = []
        for place in places:
            name = place.get("name") or "Place"
            country = place.get("country") or ""
            labels.append(f"{name}, {country}" if country else name)
        menu = self.place_menu["menu"]
        menu.delete(0, "end")
        current = self.place_var.get()
        for name in labels:
            menu.add_command(label=name, command=lambda v=name: self.place_var.set(v))
        if labels and current not in labels:
            active_key = self.app.settings.place_key(self.app.settings.place)
            active_name = next((labels[i] for i, p in enumerate(places)
                                if self.app.settings.place_key(p) == active_key), labels[0])
            self.place_var.set(active_name)

    def refresh_data(self):
        if not self._shown:
            self._fill_places()
            return
        self._fill_places()
        self._render()

    def _render(self):
        for child in self.list_box.winfo_children():
            child.destroy()
        rows = events.load_events()
        if not rows:
            label(self.list_box, i18n.t("plans.empty"), 9, fg=theme.MUTED,
                  bg=theme.BG).pack(anchor="w", pady=14)
            return
        active_key = self.app.settings.place_key(self.app.settings.place)
        place_data = dict(self.app.place_data or {})
        if active_key not in place_data:
            place_data[active_key] = {"weather": self.app.weather,
                                      "air": None}
        units = {"temp": self.app.settings.temp_unit(), "wind": self.app.settings.wind_unit()}
        for event in rows:
            self._event_card(event, place_data, units)
        self.scroll.bind_children_wheel()
        self.after(30, self.scroll.bind_children_wheel)

    def _event_card(self, event, place_data, units):
        holder = RoundCard(self.list_box, radius=16, pad=12)
        holder.pack(fill="x", pady=(0, 8))
        body = holder.body
        key = str(event.get("place_key") or "")
        data = place_data.get(key) or {}
        weather = data.get("weather")
        air = data.get("air")
        try:
            result = events.assess_event(
                event, weather, air,
                (self.app.settings.get("custom_rules", {}) or {}),
                self.app.settings.get("allergens", None))
        except Exception:
            result = {"level": "unknown", "reasons": [], "window": {}, "summary": {}}
        level = str(result.get("level") or "unknown")
        colors = {"good": theme.OK, "watch": theme.WARN, "poor": theme.EXTREME,
                  "unknown": theme.MUTED}
        color = colors.get(level, theme.MUTED)
        top = tk.Frame(body, bg=holder.fill)
        top.pack(fill="x")
        left = tk.Frame(top, bg=holder.fill)
        left.pack(side="left", fill="x", expand=True)
        label(left, str(event.get("name") or "Event"), 11, "bold", theme.TEXT,
              bg=holder.fill).pack(anchor="w")
        when = f"{event.get('date') or ''} · {event.get('start') or ''}–{event.get('end') or ''}"
        where = str(event.get("place_name") or "")
        label(left, f"{when}" + (f" · {where}" if where else ""), 8, fg=theme.MUTED,
              bg=holder.fill).pack(anchor="w", pady=(1, 0))

        right = tk.Frame(top, bg=holder.fill)
        right.pack(side="right")
        label(right, i18n.t(f"plans.level_{level}").upper(), 8, "bold", color,
              bg=holder.fill).pack(side="left", padx=(0, 8))
        PillButton(right, i18n.t("plans.remove"),
                   command=lambda eid=str(event.get("id")): self._remove(eid),
                   height=26, variant="ghost", font=theme.font(7, "bold")).pack(side="left")

        summary = events.format_window(result.get("window"), units)
        if summary:
            label(body, summary, 8, fg=theme.TEXT_SOFT, bg=holder.fill).pack(anchor="w", pady=(6, 0))
        reasons = result.get("reasons") or []
        if reasons:
            label(body, i18n.t("plans.reasons") + ": " + ", ".join(str(r) for r in reasons),
                  8, fg=color, bg=holder.fill, wraplength=760,
                  justify="left").pack(anchor="w", pady=(2, 0))
        elif level == "unknown":
            label(body, i18n.t("plans.no_forecast"), 8, fg=theme.MUTED_DIM,
                  bg=holder.fill).pack(anchor="w", pady=(2, 0))
        elif level == "good":
            label(body, i18n.t("plans.good_note"), 8, fg=mix(theme.OK, theme.TEXT, 0.2),
                  bg=holder.fill).pack(anchor="w", pady=(2, 0))

    def _add(self):
        self.note.config(text="")
        name = self.name_var.get().strip()
        labels = []
        for place in self._places:
            pname = place.get("name") or "Place"
            country = place.get("country") or ""
            labels.append(f"{pname}, {country}" if country else pname)
        try:
            idx = labels.index(self.place_var.get())
        except ValueError:
            idx = 0
        if not self._places:
            self.note.config(text=i18n.t("plans.need_place"))
            return
        place = self._places[idx]
        try:
            events.add_event(name, self.app.settings.place_key(place),
                             place.get("name") or "", self.date_var.get().strip(),
                             self.start_var.get().strip(), self.end_var.get().strip())
        except ValueError as exc:
            self.note.config(text=str(exc))
            return
        self.name_var.set("")
        self._render()
        self.app.request_refresh()

    def _remove(self, event_id: str):
        events.remove_event(event_id)
        self._render()
        self.app.request_refresh()
