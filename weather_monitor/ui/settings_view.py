"""Settings: location, units, refresh, notifications and alert sounds."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

from .. import (api, automation, autostart, config, diagnostics, diary, i18n, phoneview, qr,
                sounds, station, theme, toasts, updater, voice)
from ..store import _merge, clear_history, clear_notification_log
from ..utils import mix
from . import paint
from .icons import draw_icon, set_window_icon
from .widgets import (Chip, PillButton, RoundCard, ScrollFrame, Segmented, StyledEntry,
                      Toggle, label)


class Section(RoundCard):
    def __init__(self, master, title, subtitle="", icon="settings", color=None, pad=18):
        super().__init__(master, radius=18, pad=pad)
        color = color or theme.ACCENT
        self.header = tk.Frame(self.body, bg=self.fill)
        self.header.pack(fill="x")
        ic = tk.Canvas(self.header, width=18, height=18, bg=self.fill, highlightthickness=0, bd=0)
        ic.pack(side="left")
        draw_icon(ic, icon, 9, 9, 15, color, 1.7)
        label(self.header, title, 11, "bold", theme.TEXT, bg=self.fill).pack(side="left", padx=(8, 0))
        if subtitle:
            label(self.header, subtitle, 8, fg=theme.MUTED, bg=self.fill).pack(side="left", padx=(10, 0))
        self.content = tk.Frame(self.body, bg=self.fill)
        self.content.pack(fill="both", expand=True, pady=(12, 0))


class ResultRow(tk.Frame):
    def __init__(self, master, place, command, bg=None):
        bg = bg or theme.CARD
        super().__init__(master, bg=bg, takefocus=1, highlightthickness=1,
                         highlightbackground=bg, highlightcolor=theme.ACCENT)
        self.place = place
        self.command = command
        self.configure(cursor="hand2")
        self.bind("<Return>", lambda e: self._pick())
        self.bind("<space>", lambda e: self._pick())
        inner = tk.Frame(self, bg=bg)
        inner.pack(fill="x", padx=10, pady=6)
        pin = tk.Canvas(inner, width=16, height=16, bg=bg, highlightthickness=0, bd=0)
        pin.pack(side="left")
        draw_icon(pin, "pin", 8, 8, 12, theme.ACCENT, 1.6)
        detail = ", ".join([p for p in (place.get("admin1"), place.get("country")) if p])
        text = tk.Frame(inner, bg=bg)
        text.pack(side="left", padx=(8, 0))
        tk.Label(text, text=place["name"], font=theme.font(9, "bold"), fg=theme.TEXT, bg=bg,
                 anchor="w").pack(anchor="w")
        tk.Label(text, text=detail or "—", font=theme.font(8), fg=theme.MUTED, bg=bg,
                 anchor="w").pack(anchor="w")
        def bind_pick(widget):
            widget.bind("<Button-1>", lambda e: self._pick())
            try:
                widget.configure(cursor="hand2")
            except tk.TclError:
                pass
            for child in widget.winfo_children():
                bind_pick(child)
        bind_pick(self)
        self.bind("<Enter>", lambda e: self.configure(bg=theme.CARD_HI))
        self.bind("<Leave>", lambda e: self.configure(bg=bg))

    def _pick(self):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self.command(self.place)
        return "break"


class SoundRow(tk.Frame):
    def __init__(self, master, key, app):
        super().__init__(master, bg=app.pages_bg if hasattr(app, "pages_bg") else theme.CARD)
        self.key = key
        self.app = app
        self.bg = theme.CARD
        self.configure(bg=self.bg)
        left = tk.Frame(self, bg=self.bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=i18n.t(f"sound.{key}"), font=theme.font(9, "bold"), fg=theme.TEXT,
                 bg=self.bg, anchor="w").pack(anchor="w")
        self.status = tk.Label(left, text="", font=theme.font(8), fg=theme.MUTED, bg=self.bg,
                               anchor="w")
        self.status.pack(anchor="w")
        self.choose_btn = PillButton(self, i18n.t("settings.choose_mp3"), command=self.choose,
                                     height=30, variant="soft", font=theme.font(8, "bold"))
        self.choose_btn.pack(side="right", padx=(6, 0))
        self.play_btn = PillButton(self, i18n.t("common.play"), command=self.play, height=30,
                                   variant="ghost", font=theme.font(8, "bold"))
        self.play_btn.pack(side="right", padx=(6, 0))
        self.reset_btn = PillButton(self, i18n.t("voice.default"), command=self.reset, height=30,
                                    variant="ghost",
                                    font=theme.font(8))
        self.reset_btn.pack(side="right", padx=(0, 0))
        self.update_status()

    def update_status(self):
        custom = sounds.user_sound_path(self.key, self.app.settings)
        if custom:
            self.status.config(text=i18n.t("common.your_file", name=os.path.basename(custom)),
                               fg=theme.OK)
        elif (self.app.settings.get("emergency_tone", True)
              and self.key in config.EMERGENCY_KEYS):
            code = sounds.effective_tone_country(self.app.settings)
            override = bool(self.app.settings.get("tone_override", ""))
            prefix = i18n.t("settings.tone_override" if override else "settings.country_tone")
            self.status.config(text=i18n.t("settings.tone_status", source=prefix,
                                           code=code or i18n.t("settings.generic_lower")),
                               fg=theme.ACCENT2)
        else:
            self.status.config(text=i18n.t("settings.builtin_alert_tone"), fg=theme.MUTED)

    def choose(self):
        path = filedialog.askopenfilename(
            title=i18n.t("common.choose_sound_title", sound=i18n.t(f"sound.{self.key}")),
            filetypes=[(i18n.t("common.mp3_audio"), "*.mp3"),
                       (i18n.t("common.wav_audio"), "*.wav"),
                       (i18n.t("common.all_files"), "*.*")],
        )
        if not path:
            return
        try:
            target = sounds.import_sound(path, self.key)
            self.app.settings.set(f"sounds.{self.key}", str(target))
            self.app.settings.save()
            self.update_status()
            self.play()
        except ValueError as exc:
            self.status.config(text=str(exc), fg=theme.EXTREME)
        except OSError as exc:
            self.status.config(text=i18n.t("settings.copy_failed", error=exc), fg=theme.EXTREME)

    def play(self):
        self.app.play_alert_sound(self.key)

    def reset(self):
        self.app.settings.set(f"sounds.{self.key}", "")
        self.app.settings.save()
        self.update_status()


class ThemeTile(tk.Canvas):
    """Small clickable theme swatch."""

    W, H = 84, 58

    def __init__(self, master, key, title, on_pick, selected=False, bg=None):
        bg = bg or theme.CARD
        super().__init__(master, width=self.W, height=self.H, bg=bg, highlightthickness=1,
                         highlightbackground=bg, highlightcolor=theme.ACCENT,
                         takefocus=1, bd=0, cursor="hand2")
        self.key = key
        self.title = title
        self.on_pick = on_pick
        self.selected = selected
        self.swatch_bg = bg
        self.bind("<Button-1>", lambda e: self._pick())
        self.bind("<Return>", lambda e: self._pick())
        self.bind("<space>", lambda e: self._pick())
        self._draw()

    def _pick(self):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self.on_pick(self.key)
        return "break"

    def _draw(self):
        self.delete("all")
        w, h = self.W, self.H
        if self.key == "custom":
            bg, card, accent = theme.BG, theme.CARD, theme.ACCENT
        else:
            bg, card, accent = theme.preview(self.key)
        border = theme.ACCENT if self.selected else theme.BORDER
        self.create_rectangle(0, 0, w, h, fill=self.swatch_bg, outline="")
        self.create_rectangle(1, 1, w - 1, 41, fill=bg, outline=border,
                              width=2 if self.selected else 1)
        self.create_rectangle(7, 7, w - 22, 34, fill=card, outline="")
        self.create_rectangle(7, 7, 12, 34, fill=accent, outline="")
        self.create_rectangle(16, 13, w - 28, 17, fill=accent, outline="")
        self.create_text(w / 2, 50, text=self.title, font=theme.font(7, "bold" if self.selected else "normal"),
                         fill=theme.TEXT if self.selected else theme.MUTED)


class CustomThemeDialog(tk.Toplevel):
    """Colour picker for a personal theme."""

    FIELDS = (("bg", "settings.field_background"), ("card", "settings.field_cards"),
              ("accent", "settings.field_accent"), ("text", "settings.field_text"),
              ("muted", "settings.field_secondary_text"))

    def __init__(self, app, on_saved):
        super().__init__(app)
        set_window_icon(self)
        self.app = app
        self.on_saved = on_saved
        self.title(i18n.t("settings.custom_theme"))
        self.configure(bg=theme.BG)
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()
        base = (app.settings.get("theme_custom", {}) or {}) if theme.ACTIVE_THEME == "custom" else {}
        self.values = {
            "bg": base.get("bg") or theme.BG,
            "card": base.get("card") or theme.CARD,
            "accent": base.get("accent") or theme.ACCENT,
            "text": base.get("text") or theme.TEXT,
            "muted": base.get("muted") or theme.MUTED,
            "corner": float(base.get("corner", 0.0) or 0.0),
        }
        self.swatches = {}

        wrap = tk.Frame(self, bg=theme.BG, padx=20, pady=16)
        wrap.pack(fill="both", expand=True)
        tk.Label(wrap, text=i18n.t("settings.custom_title"), font=theme.font(13, "bold"),
                 fg=theme.TEXT, bg=theme.BG).pack(anchor="w")
        tk.Label(wrap, text=i18n.t("settings.custom_lead"),
                 font=theme.font(8), fg=theme.MUTED, bg=theme.BG).pack(anchor="w", pady=(2, 12))

        for key, title in self.FIELDS:
            row = tk.Frame(wrap, bg=theme.BG)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=i18n.t(title), font=theme.font(9), fg=theme.TEXT_SOFT, bg=theme.BG,
                     width=16, anchor="w").pack(side="left")
            sw = tk.Canvas(row, width=96, height=24, bg=theme.BG, highlightthickness=0, bd=0,
                           cursor="hand2")
            sw.pack(side="left")
            sw.bind("<Button-1>", lambda e, k=key: self._pick(k))
            self.swatches[key] = sw
            tk.Label(row, text=i18n.t("settings.click_to_change"), font=theme.font(7),
                     fg=theme.MUTED, bg=theme.BG).pack(side="left", padx=(8, 0))

        corner_row = tk.Frame(wrap, bg=theme.BG)
        corner_row.pack(fill="x", pady=(12, 0))
        tk.Label(corner_row, text=i18n.t("settings.corners"), font=theme.font(9),
                 fg=theme.TEXT_SOFT, bg=theme.BG, width=16,
                 anchor="w").pack(side="left")
        self.corner = Segmented(corner_row, [("0.0", i18n.t("settings.corner_sharp")),
                                             ("0.35", i18n.t("settings.corner_soft")),
                                             ("0.7", i18n.t("settings.corner_round"))],
                                str(self.values["corner"]), self._set_corner, bg=theme.BG,
                                height=28, font=theme.font(8, "bold"))
        self.corner.pack(side="left")

        self.preview = tk.Canvas(wrap, height=74, bg=theme.BG, highlightthickness=0, bd=0)
        self.preview.pack(fill="x", pady=(14, 0))
        self.hint = tk.Label(wrap, text="", font=theme.font(8), fg=theme.WARN, bg=theme.BG,
                             anchor="w", justify="left")
        self.hint.pack(fill="x", pady=(6, 0))

        btns = tk.Frame(wrap, bg=theme.BG)
        btns.pack(fill="x", pady=(14, 0))
        PillButton(btns, i18n.t("settings.save_apply"), command=self._save, height=34,
                   font=theme.font(9, "bold")).pack(side="right")
        PillButton(btns, i18n.t("common.cancel"), command=self.destroy, height=34, variant="ghost",
                   font=theme.font(9)).pack(side="right", padx=(0, 8))
        PillButton(btns, i18n.t("settings.start_from_current"), command=self._from_current, height=34,
                   variant="ghost", font=theme.font(9)).pack(side="left")

        self._redraw()
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_width()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ------------------------------------------------------------------
    def _from_current(self):
        self.values.update({"bg": theme.BG, "card": theme.CARD, "accent": theme.ACCENT,
                            "text": theme.TEXT, "muted": theme.MUTED})
        self._redraw()

    def _pick(self, key):
        rgb, hex_color = colorchooser.askcolor(color=self.values[key], parent=self,
                                               title=i18n.t("settings.pick_colour"))
        if hex_color:
            self.values[key] = hex_color.upper()
            self._redraw()

    def _set_corner(self, value):
        self.values["corner"] = float(value)
        self._redraw()

    def _redraw(self):
        for key, sw in self.swatches.items():
            sw.delete("all")
            sw.create_rectangle(0, 0, 95, 23, fill=self.values[key], outline=theme.BORDER)
        self.preview.delete("all")
        w = max(200, self.preview.winfo_width())
        bg, card, accent = self.values["bg"], self.values["card"], self.values["accent"]
        self.preview.create_rectangle(0, 0, w, 74, fill=bg, outline="")
        self.preview.create_rectangle(10, 10, w - 10, 64, fill=card, outline="")
        self.preview.create_rectangle(10, 10, 16, 64, fill=accent, outline="")
        self.preview.create_text(28, 26, text=i18n.t("settings.preview_title"), anchor="w",
                                 font=theme.font(9, "bold"), fill=self.values["text"])
        self.preview.create_text(28, 46, text=i18n.t("settings.preview_secondary"), anchor="w",
                                 font=theme.font(8), fill=self.values["muted"])
        self.preview.create_rectangle(10, 60, w - 10, 64, fill=accent, outline="")
        ratio = theme.contrast(self.values["text"], self.values["card"])
        self.hint.config(
            text="" if ratio >= 3.0 else
            i18n.t("settings.low_contrast"))

    def _save(self):
        self.grab_release()
        self.destroy()
        self.on_saved(dict(self.values))


class ToneDialog(tk.Toplevel):
    """Pick any built-in emergency tone, or go back to the country default."""

    def __init__(self, app, on_done):
        super().__init__(app)
        set_window_icon(self)
        self.app = app
        self.on_done = on_done
        self.title(i18n.t("settings.choose_tone"))
        self.configure(bg=theme.BG)
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()
        self.geometry("540x600")

        head = tk.Frame(self, bg=theme.BG)
        head.pack(fill="x", padx=18, pady=(16, 8))
        label(head, i18n.t("settings.choose_tone"), 13, "bold", theme.TEXT).pack(anchor="w")
        label(head, i18n.t("settings.tone_dialog_note"),
              8, fg=theme.MUTED, bg=theme.BG).pack(anchor="w", pady=(2, 0))

        code = sounds.effective_tone_country(self.app.settings)
        auto = tk.Frame(self, bg=theme.CARD)
        auto.pack(fill="x", padx=18, pady=(4, 8))
        ainfo = tk.Frame(auto, bg=theme.CARD)
        ainfo.pack(side="left", fill="x", expand=True, padx=12, pady=8)
        label(ainfo, i18n.t("settings.tone_auto"), 9, "bold", theme.TEXT,
              bg=theme.CARD).pack(anchor="w")
        label(ainfo, i18n.t("settings.tone_auto_line",
                            code=code or i18n.t("settings.generic"),
                            style=sounds.tone_style(code)), 8, fg=theme.MUTED,
              bg=theme.CARD).pack(anchor="w")
        PillButton(auto, i18n.t("common.use"), command=lambda: self._use(""), height=28,
                   width=68, variant="soft", font=theme.font(8, "bold")).pack(side="right", padx=10)

        scroll = ScrollFrame(self, bg=theme.BG)
        scroll.pack(fill="both", expand=True, padx=18)
        for option in sounds.tone_options():
            row = tk.Frame(scroll.inner, bg=theme.CARD)
            row.pack(fill="x", pady=2)
            info = tk.Frame(row, bg=theme.CARD)
            info.pack(side="left", fill="x", expand=True, padx=12, pady=7)
            label(info, option["label"], 9, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w")
            label(info, i18n.t("settings.tone_example", code=option['code']), 8,
                  fg=theme.MUTED, bg=theme.CARD).pack(anchor="w")
            PillButton(row, i18n.t("common.use"),
                       command=lambda c=option["code"]: self._use(c), height=28,
                       width=64, variant="soft",
                       font=theme.font(8, "bold")).pack(side="right", padx=8)
            PillButton(row, i18n.t("common.play"),
                       command=lambda c=option["code"]: self._play(c), height=28,
                       width=64, variant="ghost",
                       font=theme.font(8)).pack(side="right")

        footer = tk.Frame(self, bg=theme.BG)
        footer.pack(fill="x", padx=18, pady=12)
        PillButton(footer, i18n.t("common.close"), command=self._close, height=32,
                   variant="ghost", font=theme.font(9)).pack(side="right")
        self.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - self.winfo_width()) // 2
        y = app.winfo_rooty() + (app.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _play(self, code):
        seed = code or sounds.effective_tone_country(self.app.settings) or "XX"
        path = sounds.emergency_tone(seed)
        if path:
            sounds.player().play_file(path, volume=int(self.app.settings.get("sound_volume", 85)))

    def _use(self, code):
        self.app.settings.set("tone_override", code)
        self.app.settings.save()
        self.on_done()
        self._close()

    def _close(self):
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass


class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.results = []
        self._search_token = 0
        self._update_result = None
        self._update_asset = None
        self._release_url = ""
        self._installing = False
        self._autostart_busy = False

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="nsew")
        head.grid_columnconfigure(0, weight=1)
        head.grid_rowconfigure(1, weight=1)
        titlebar = tk.Frame(head, bg=theme.BG)
        titlebar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(titlebar, i18n.t("settings.title"), 16, "bold", theme.TEXT).pack(side="left")
        self.version_chip = Chip(titlebar, f"v{config.VERSION}", theme.ACCENT, bg=theme.BG)
        self.version_chip.pack(side="left", padx=10)
        self.status_note = label(titlebar, "", 8, fg=theme.MUTED)
        self.status_note.pack(side="right")

        self.scroll = ScrollFrame(head, bg=theme.BG)
        self.scroll.grid(row=1, column=0, sticky="nsew")
        wrap = self.scroll.inner

        # ---------------- appearance
        look = Section(wrap, i18n.t("settings.appearance"), i18n.t("settings.appearance_note"),
                       "sun", theme.ACCENT2)
        look.pack(fill="x", pady=(0, 12))
        tiles = tk.Frame(look.content, bg=look.fill)
        tiles.pack(fill="x")
        self.theme_tiles = []
        current = self.app.settings.get("theme", "graphite")
        for key in theme.THEME_ORDER:
            tile = ThemeTile(tiles, key, theme.palette_label(key), self._pick_theme,
                             selected=(key == current), bg=look.fill)
            tile.pack(side="left", padx=(0, 6))
            self.theme_tiles.append(tile)
        custom = ThemeTile(tiles, "custom", i18n.t("settings.tone_custom"), self._pick_theme,
                           selected=(current == "custom"), bg=look.fill)
        custom.pack(side="left")
        self.theme_tiles.append(custom)
        note_row = tk.Frame(look.content, bg=look.fill)
        note_row.pack(fill="x", pady=(8, 0))
        label(note_row, i18n.t("settings.custom_note"), 8,
              fg=theme.MUTED, bg=look.fill).pack(side="left")
        PillButton(note_row, i18n.t("settings.edit_custom"), command=self._open_custom, height=28,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="right")
        language_row = tk.Frame(look.content, bg=look.fill)
        language_row.pack(fill="x", pady=4)
        label(language_row, i18n.t("settings.language"), 9, fg=theme.TEXT_SOFT,
              bg=look.fill).pack(side="left")
        self.language_names = {name: code for code, name in i18n.LANGUAGES}
        self.language_var = tk.StringVar(value=i18n.language_name(i18n.language()))
        self.language_menu = tk.OptionMenu(language_row, self.language_var,
                                           *[name for _code, name in i18n.LANGUAGES],
                                           command=self._set_language_name)
        self.language_menu.configure(bg=theme.CARD_HI, fg=theme.TEXT,
                                     activebackground=theme.ACCENT,
                                     activeforeground=theme.ON_ACCENT, highlightthickness=0,
                                     bd=0, font=theme.font(8), width=14, anchor="w")
        self.language_menu["menu"].configure(bg=theme.CARD_HI, fg=theme.TEXT, font=theme.font(8))
        self.language_menu.pack(side="right")
        self.text_seg = self._segment_row(
            look, i18n.t("settings.text_size"),
            [("1.0", "100%"), ("1.25", "125%"), ("1.5", "150%")],
            str(theme.font_scale()), self._set_text_scale)
        self.motion_seg = self._segment_row(
            look, i18n.t("settings.motion"),
            [("full", i18n.t("settings.motion_full")),
             ("reduced", i18n.t("settings.motion_reduced"))],
            "reduced" if self.app.settings.get("reduce_motion", False) else "full",
            self._set_motion)
        radar_cfg = self.app.settings.get("radar", {}) or {}
        self.cb_toggle = self._toggle_row(
            look, i18n.t("settings.colorblind"), bool(radar_cfg.get("colorblind", False)),
            self._set_colorblind)

        # ---------------- location
        loc = Section(wrap, i18n.t("settings.location"), i18n.t("settings.loc_note"), "pin")
        loc.pack(fill="x", pady=(0, 12))
        self.location_section = loc
        row = tk.Frame(loc.content, bg=loc.fill)
        row.pack(fill="x")
        self.search_var = tk.StringVar()
        self.entry = StyledEntry(row, textvariable=self.search_var, icon="search", height=40)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.entry.bind("<Return>", lambda e: self.do_search())
        search_btn = PillButton(row, i18n.t("settings.search"), command=self.do_search,
                                height=38, width=96,
                                font=theme.font(9, "bold"))
        search_btn.pack(side="left", padx=(8, 0))
        detect = PillButton(row, i18n.t("settings.detect"), command=self.detect,
                            height=38, width=96, variant="soft",
                            font=theme.font(9, "bold"))
        detect.pack(side="left", padx=(8, 0))
        pick_row = tk.Frame(loc.content, bg=loc.fill)
        pick_row.pack(fill="x", pady=(8, 0))
        PillButton(pick_row, i18n.t("settings.map_pick"), command=self._open_map_picker,
                   height=32, variant="soft", icon="pin",
                   font=theme.font(8, "bold")).pack(side="left")

        self.current_line = label(loc.content, "", 9, fg=theme.TEXT_SOFT, bg=loc.fill)
        self.current_line.pack(anchor="w", pady=(10, 0))
        self.results_box = tk.Frame(loc.content, bg=loc.fill)
        self.results_box.pack(fill="x", pady=(6, 0))

        # ---------------- places
        places = Section(wrap, i18n.t("settings.places"), i18n.t("settings.place_hint"),
                        "pin", theme.ACCENT2)
        places.pack(fill="x", pady=(0, 12))
        self.places_section = places
        self.places_fill = places.fill
        self.places_box = tk.Frame(places.content, bg=places.fill)
        self.places_box.pack(fill="x")
        self.travel_box = tk.Frame(places.content, bg=places.fill)
        self.travel_box.pack(fill="x", pady=(8, 0))
        self._render_places()
        self._render_travel()

        # ---------------- units
        units = Section(wrap, i18n.t("settings.units"), "", "forecast", "#B98CFF")
        units.pack(fill="x", pady=(0, 12))
        self.temp_seg = self._segment_row(units, i18n.t("hazard.temp"), [
            ("c", "°C"), ("f", "°F")], self.app.settings.temp_unit(), self._set_temp_unit)
        self.wind_seg = self._segment_row(units, i18n.t("settings.wind_speed"), [
            ("kmh", "km/h"), ("mph", "mph"), ("ms", "m/s"), ("kn", "kn")],
            self.app.settings.wind_unit(), self._set_wind_unit)
        self.pressure_seg = self._segment_row(units, i18n.t("common.pressure"), [
            ("hpa", "hPa"), ("inhg", "inHg"), ("mmhg", "mmHg")],
            self.app.settings.pressure_unit(), self._set_pressure_unit)

        # ---------------- refresh
        refresh = Section(wrap, i18n.t("settings.refresh"),
                          i18n.t("settings.refresh_sub"), "refresh", "#5FD3C4")
        refresh.pack(fill="x", pady=(0, 12))
        self.refresh_seg = self._segment_row(
            refresh, i18n.t("settings.interval"),
            [(str(m), i18n.t("common.minutes", count=m)) for m in config.REFRESH_CHOICES],
            str(self.app.settings.get("refresh_minutes", 5)), self._set_refresh)
        self.refresh_note = label(refresh.content, "", 8, fg=theme.MUTED, bg=refresh.fill)
        self.refresh_note.pack(anchor="w", pady=(6, 0))

        # ---------------- notifications
        notif = Section(wrap, i18n.t("settings.notifications"),
                        i18n.t("settings.notif_sub"), "bell", theme.WARN)
        notif.pack(fill="x", pady=(0, 12))
        self.notif_section = notif
        self.notify_toggle = self._toggle_row(
            notif, i18n.t("settings.show_notifications"),
            self.app.settings.get("notifications", True), self._set_notifications)
        self.official_toggle = self._toggle_row(
            notif, i18n.t("settings.official_warnings"),
            self.app.settings.get("notify_official", True),
            lambda v: self._set_flag("notify_official", v))
        self.derived_toggle = self._toggle_row(
            notif, i18n.t("settings.forecast_alerts"),
            self.app.settings.get("notify_derived", True),
            lambda v: self._set_flag("notify_derived", v))
        self.ack_toggle = self._toggle_row(
            notif, i18n.t("settings.repeat_alerts"),
            bool((self.app.settings.get("alert_ack", {}) or {}).get("enabled", True)),
            self._set_ack_enabled)
        self.updates_toggle = self._toggle_row(
            notif, i18n.t("settings.warning_updates"),
            self.app.settings.get("alert_updates", True),
            lambda v: self._set_flag("alert_updates", v))
        self.all_clear_toggle = self._toggle_row(
            notif, i18n.t("settings.all_clear_notices"),
            self.app.settings.get("all_clear", True),
            lambda v: self._set_flag("all_clear", v))
        sev_row = tk.Frame(notif.content, bg=notif.fill)
        sev_row.pack(fill="x", pady=(8, 0))
        label(sev_row, i18n.t("settings.min_severity"), 9, fg=theme.TEXT_SOFT,
              bg=notif.fill).pack(side="left")
        self.sev_seg = Segmented(sev_row, [("minor", i18n.t("settings.sev_all")),
                                           ("moderate", i18n.t("settings.sev_moderate")),
                                           ("severe", i18n.t("settings.sev_severe")),
                                           ("extreme", i18n.t("settings.sev_extreme"))],
                                 self.app.settings.get("notify_min_severity", "minor"),
                                 self._set_min_severity, bg=notif.fill, height=30,
                                 font=theme.font(8, "bold"))
        self.sev_seg.pack(side="right")
        snd_row = tk.Frame(notif.content, bg=notif.fill)
        snd_row.pack(fill="x", pady=(6, 0))
        label(snd_row, i18n.t("settings.sound_level"), 9, fg=theme.TEXT_SOFT,
              bg=notif.fill).pack(side="left")
        self.sound_seg = Segmented(
            snd_row, [("all", i18n.t("settings.sound_all")),
                      ("severe", i18n.t("settings.sound_severe")),
                      ("extreme", i18n.t("settings.sound_extreme"))],
            self.app.settings.get("sound_min_severity", "severe"),
            self._set_sound_level, bg=notif.fill, height=30, font=theme.font(8, "bold"))
        self.sound_seg.pack(side="right")
        cd_row = tk.Frame(notif.content, bg=notif.fill)
        cd_row.pack(fill="x", pady=(6, 0))
        label(cd_row, i18n.t("settings.cooldown"), 9, fg=theme.TEXT_SOFT,
              bg=notif.fill).pack(side="left")
        self.cooldown_seg = Segmented(
            cd_row, [("0", i18n.t("settings.cooldown_none")),
                     ("30", i18n.t("settings.cooldown_30")),
                     ("120", i18n.t("settings.cooldown_120"))],
            str(int(self.app.settings.get("notify_cooldown_minutes", 30) or 0)),
            self._set_cooldown, bg=notif.fill, height=30, font=theme.font(8, "bold"))
        self.cooldown_seg.pack(side="right")
        test_row = tk.Frame(notif.content, bg=notif.fill)
        test_row.pack(fill="x", pady=(10, 0))
        PillButton(test_row, i18n.t("settings.send_test"), command=self._test,
                   height=32, variant="soft", font=theme.font(8, "bold")).pack(side="left")

        type_head = tk.Frame(notif.content, bg=notif.fill)
        type_head.pack(fill="x", pady=(12, 2))
        label(type_head, i18n.t("notify.types"), 8, "bold", theme.MUTED,
              bg=notif.fill).pack(side="left")
        types = self.app.settings.get("notify_types", {}) or {}
        grid = tk.Frame(notif.content, bg=notif.fill)
        grid.pack(fill="x")
        for idx, cat in enumerate(config.NOTIFY_CATEGORIES):
            cell = tk.Frame(grid, bg=notif.fill)
            cell.grid(row=idx % 9, column=idx // 9, sticky="ew", padx=(0, 20), pady=1)
            label(cell, config.NOTIFY_LABELS.get(cat, cat), 8, fg=theme.TEXT_SOFT,
                  bg=notif.fill).pack(side="left")
            Toggle(cell, types.get(cat, True),
                   lambda v, k=cat: self._set_notify_type(k, v),
                   width=36, height=20, bg=notif.fill).pack(side="left", padx=(8, 0))
        grid.grid_columnconfigure(0, weight=1, uniform="types")
        grid.grid_columnconfigure(1, weight=1, uniform="types")
        grid.grid_columnconfigure(2, weight=1, uniform="types")

        quiet = self.app.settings.get("quiet_hours", {}) or {}
        quiet_row = tk.Frame(notif.content, bg=notif.fill)
        quiet_row.pack(fill="x", pady=(12, 0))
        label(quiet_row, i18n.t("settings.quiet"), 9, "bold", theme.TEXT,
              bg=notif.fill).pack(side="left")
        self.quiet_toggle = Toggle(quiet_row, quiet.get("enabled", False),
                                   self._set_quiet_enabled, bg=notif.fill)
        self.quiet_toggle.pack(side="left", padx=(8, 0))
        label(quiet_row, i18n.t("settings.quiet_from"), 8, fg=theme.MUTED,
              bg=notif.fill).pack(side="left", padx=(18, 4))
        self.quiet_start = self._time_entry(quiet_row, quiet.get("start", "22:00"),
                                            lambda v: self._save_quiet("start", v,
                                                                       self.quiet_start))
        label(quiet_row, i18n.t("settings.quiet_to"), 8, fg=theme.MUTED,
              bg=notif.fill).pack(side="left", padx=4)
        self.quiet_end = self._time_entry(quiet_row, quiet.get("end", "07:00"),
                                          lambda v: self._save_quiet("end", v,
                                                                     self.quiet_end))
        self.quiet_extreme = Toggle(quiet_row, quiet.get("allow_extreme", True),
                                    self._set_quiet_extreme, width=36, height=20,
                                    bg=notif.fill)
        self.quiet_extreme.pack(side="right")
        label(quiet_row, i18n.t("settings.allow_extreme"), 8, fg=theme.MUTED,
              bg=notif.fill).pack(side="right")
        label(notif.content, i18n.t("settings.quiet_note"), 8, fg=theme.MUTED_DIM,
              bg=notif.fill).pack(anchor="w", pady=(3, 0))

        brief = self.app.settings.get("briefing", {}) or {}
        brief_row = tk.Frame(notif.content, bg=notif.fill)
        brief_row.pack(fill="x", pady=(10, 0))
        label(brief_row, i18n.t("settings.briefing"), 9, "bold", theme.TEXT,
              bg=notif.fill).pack(side="left")
        self.brief_toggle = Toggle(brief_row, brief.get("enabled", False),
                                   self._set_briefing_enabled, bg=notif.fill)
        self.brief_toggle.pack(side="left", padx=(8, 0))
        self.brief_time = self._time_entry(brief_row, brief.get("time", "07:30"),
                                           self._save_briefing)
        self.brief_time.pack(side="right")
        label(notif.content, i18n.t("settings.briefing_note"), 8, fg=theme.MUTED_DIM,
              bg=notif.fill).pack(anchor="w", pady=(3, 0))

        # ---------------- custom rules
        rules = self.app.settings.get("custom_rules", {}) or {}
        rsec = Section(wrap, i18n.t("settings.rules"), i18n.t("rules.note"), "gauge", "#FFB35C")
        rsec.pack(fill="x", pady=(0, 12))
        self.rules_toggle = self._toggle_row(
            rsec, i18n.t("rules.enabled"), rules.get("enabled", False),
            self._set_rules_enabled)
        self.rule_entries = {}
        self.rule_units = {}
        for key, title, unit in (
                ("wind", i18n.t("rules.wind"), self._wind_unit_label()),
                ("rain", i18n.t("rules.rain"), "mm/h"),
                ("heat", i18n.t("rules.heat"), f"°{self.app.settings.temp_unit().upper()}"),
                ("cold", i18n.t("rules.cold"), f"°{self.app.settings.temp_unit().upper()}"),
                ("pressure_drop", i18n.t("rules.pressure"), "hPa/3h")):
            row = tk.Frame(rsec.content, bg=rsec.fill)
            row.pack(fill="x", pady=2)
            label(row, title, 9, fg=theme.TEXT_SOFT, bg=rsec.fill).pack(side="left")
            entry = self._rule_entry(row, key, rules.get(key, 0))
            self.rule_entries[key] = entry
            self.rule_units[key] = unit
            label(row, unit, 8, fg=theme.MUTED, bg=rsec.fill).pack(side="left", padx=(6, 0))
        label(rsec.content, i18n.t("rules.off_note"), 8, fg=theme.MUTED_DIM,
              bg=rsec.fill).pack(anchor="w", pady=(4, 0))

        # ---------------- seasonal mute
        msec = Section(wrap, i18n.t("settings.mute"), i18n.t("mute.note"), "bell", "#B98CFF")
        msec.pack(fill="x", pady=(0, 12))
        self.mute_fill = msec.fill
        self.mute_section = msec
        mrow = tk.Frame(msec.content, bg=msec.fill)
        mrow.pack(fill="x")
        self.mute_choices = [(cat, config.NOTIFY_LABELS.get(cat, cat))
                             for cat in config.NOTIFY_CATEGORIES]
        self.mute_var = tk.StringVar(value=self.mute_choices[0][1])
        self.mute_menu = self._option_menu(mrow, self.mute_var,
                                           [name for _cat, name in self.mute_choices], 150)
        self.mute_days = Segmented(mrow, [("7", i18n.t("settings.days_7")),
                                          ("30", i18n.t("settings.days_30")),
                                          ("90", i18n.t("settings.days_90"))],
                                   "7", bg=msec.fill, height=28, font=theme.font(8, "bold"))
        self.mute_days.pack(side="left", padx=(8, 0))
        PillButton(mrow, i18n.t("mute.pause"), command=self._set_mute, height=28,
                   variant="soft", font=theme.font(8, "bold")).pack(side="left", padx=(8, 0))
        drow = tk.Frame(msec.content, bg=msec.fill)
        drow.pack(fill="x", pady=(5, 0))
        label(drow, i18n.t("mute.or_until"), 8, fg=theme.MUTED, bg=msec.fill).pack(side="left")
        self.mute_date = tk.Entry(drow, width=11, bd=0, relief="flat", bg=theme.CARD_HI,
                                  fg=theme.TEXT, insertbackground=theme.ACCENT,
                                  font=theme.font(8), justify="center")
        self.mute_date.pack(side="left", padx=(6, 0))
        self.mute_box = tk.Frame(msec.content, bg=msec.fill)
        self.mute_box.pack(fill="x", pady=(6, 0))
        self._render_mutes()

        # ---------------- voice
        vsec = Section(wrap, i18n.t("settings.voice"), i18n.t("voice.note"), "sound", "#5FD3C4")
        vsec.pack(fill="x", pady=(0, 12))
        vcfg = self.app.settings.get("voice", {}) or {}
        self.voice_toggle = self._toggle_row(
            vsec, i18n.t("voice.enabled"), vcfg.get("enabled", False), self._set_voice_enabled)
        self.voice_extreme = self._toggle_row(
            vsec, i18n.t("voice.extreme"), vcfg.get("extreme_only", False),
            self._set_voice_extreme)
        self.voice_rate = self._segment_row(
            vsec, i18n.t("voice.rate"), [("-2", i18n.t("voice.slow")),
                                          ("0", i18n.t("voice.normal")),
                                          ("2", i18n.t("voice.fast"))],
            str(int(vcfg.get("rate") or 0)), self._set_voice_rate)
        vname = tk.Frame(vsec.content, bg=vsec.fill)
        vname.pack(fill="x", pady=(4, 0))
        label(vname, i18n.t("voice.voice"), 9, fg=theme.TEXT_SOFT,
              bg=vsec.fill).pack(side="left")
        self.voice_var = tk.StringVar(value=vcfg.get("name") or i18n.t("voice.default"))
        self.voice_menu = self._option_menu(vname, self.voice_var,
                                            [i18n.t("voice.default")], 220)
        self._voice_names = None
        threading.Thread(target=self._load_voices, daemon=True).start()
        self.after(200, self._poll_voices)
        vrow = tk.Frame(vsec.content, bg=vsec.fill)
        vrow.pack(fill="x", pady=(6, 0))
        PillButton(vrow, i18n.t("voice.test"), command=self._test_voice, height=28,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="left")
        self.voice_note = label(vrow, "", 8, fg=theme.MUTED, bg=vsec.fill)
        self.voice_note.pack(side="left", padx=(10, 0))

        # ---------------- sounds
        snd = Section(wrap, i18n.t("settings.sounds"), i18n.t("settings.sounds_sub"),
                      "sound", "#FFB35C")
        snd.pack(fill="x", pady=(0, 12))
        self.sound_section = snd
        eth = tk.Frame(snd.content, bg=snd.fill)
        eth.pack(fill="x", pady=(0, 6))
        label(eth, i18n.t("settings.tone_note"), 9, fg=theme.TEXT_SOFT,
              bg=snd.fill).pack(side="left")
        self.emergency_toggle = Toggle(eth, self.app.settings.get("emergency_tone", True),
                                        self._set_emergency, bg=snd.fill)
        self.emergency_toggle.pack(side="right")
        tone_row = tk.Frame(snd.content, bg=snd.fill)
        tone_row.pack(fill="x", pady=(0, 6))
        label(tone_row, i18n.t("settings.tone_source"), 8, fg=theme.MUTED,
              bg=snd.fill).pack(side="left")
        self.tone_note = label(tone_row, "", 8, fg=theme.ACCENT2, bg=snd.fill)
        self.tone_note.pack(side="left", padx=(8, 0))
        PillButton(tone_row, i18n.t("settings.choose_tone"), command=self._open_tone,
                   height=26, variant="ghost", font=theme.font(8, "bold")).pack(side="right")
        volume = int(self.app.settings.get("sound_volume", 85))
        volume = min((25, 50, 75, 100), key=lambda v: abs(v - volume))
        self.app.settings.set("sound_volume", volume)
        self.app.settings.save()
        self.volume_seg = self._segment_row(
            snd, i18n.t("settings.volume"), [(str(v), f"{v}%") for v in (25, 50, 75, 100)],
            str(volume), self._set_volume)
        test_row = tk.Frame(snd.content, bg=snd.fill)
        test_row.pack(fill="x", pady=(0, 4))
        PillButton(test_row, i18n.t("settings.test_tone"), command=self._test_emergency,
                   height=28, variant="ghost",
                   font=theme.font(8, "bold")).pack(side="left")
        self.emergency_note = label(test_row, "", 8, fg=theme.MUTED, bg=snd.fill)
        self.emergency_note.pack(side="left", padx=(10, 0))
        self.sound_rows = []
        for key in config.SOUND_KEYS:
            row = SoundRow(snd.content, key, self.app)
            row.configure(bg=snd.fill)
            for child in row.winfo_children():
                child.configure(bg=snd.fill)
                for sub in child.winfo_children():
                    if isinstance(sub, tk.Label):
                        sub.configure(bg=snd.fill)
            row.pack(fill="x", pady=4)
            self.sound_rows.append(row)

        # ---------------- home weather station
        st_cfg = self.app.settings.get("station", {}) or {}
        stsec = Section(wrap, i18n.t("settings.station"), i18n.t("settings.station_note"),
                        "home", "#5FD3C4")
        stsec.pack(fill="x", pady=(0, 12))
        self.station_toggle = self._toggle_row(stsec, i18n.t("settings.station_enabled"),
                                               bool(st_cfg.get("enabled")),
                                               self._set_station_enabled)
        st_row = tk.Frame(stsec.content, bg=stsec.fill)
        st_row.pack(fill="x", pady=(6, 0))
        label(st_row, i18n.t("settings.station_source"), 8, fg=theme.MUTED,
              bg=stsec.fill).pack(side="left")
        self.station_var = tk.StringVar(value=str(st_cfg.get("source") or ""))
        self.station_entry = tk.Entry(st_row, textvariable=self.station_var, width=42,
                                      bg=theme.CARD_HI, fg=theme.TEXT,
                                      insertbackground=theme.ACCENT, relief="flat",
                                      highlightthickness=1, highlightbackground=theme.BORDER,
                                      highlightcolor=theme.ACCENT, font=theme.font(9))
        self.station_entry.pack(side="left", padx=(8, 8), fill="x", expand=True)
        PillButton(st_row, i18n.t("common.save"), command=self._save_station,
                   height=28, variant="soft", font=theme.font(8, "bold")).pack(side="left")
        PillButton(st_row, i18n.t("common.test"), command=self._test_station,
                   height=28, variant="ghost", font=theme.font(8, "bold")).pack(side="left", padx=(6, 0))
        self.station_status = label(stsec.content, "", 8, fg=theme.MUTED, bg=stsec.fill,
                                    wraplength=760, justify="left")
        self.station_status.pack(anchor="w", pady=(6, 0))
        label(stsec.content, i18n.t("settings.station_formats"), 7, fg=theme.MUTED_DIM,
              bg=stsec.fill, wraplength=760, justify="left").pack(anchor="w", pady=(2, 0))

        # ---------------- local automation
        auto_cfg = self.app.settings.get("automation", {}) or {}
        auto_sec = Section(wrap, i18n.t("settings.automation"), i18n.t("settings.automation_note"),
                           "link", "#FFB35C")
        auto_sec.pack(fill="x", pady=(0, 12))
        self.automation_toggle = self._toggle_row(
            auto_sec, i18n.t("settings.automation_enabled"),
            bool(auto_cfg.get("enabled")), self._set_automation_enabled)
        au_row = tk.Frame(auto_sec.content, bg=auto_sec.fill)
        au_row.pack(fill="x", pady=(6, 0))
        label(au_row, i18n.t("settings.automation_url"), 8, fg=theme.MUTED,
              bg=auto_sec.fill).pack(side="left")
        self.automation_var = tk.StringVar(value=str(auto_cfg.get("url") or ""))
        tk.Entry(au_row, textvariable=self.automation_var, width=46, bg=theme.CARD_HI,
                 fg=theme.TEXT, insertbackground=theme.ACCENT, relief="flat",
                 highlightthickness=1, highlightbackground=theme.BORDER,
                 highlightcolor=theme.ACCENT, font=theme.font(9)).pack(
            side="left", padx=(8, 8), fill="x", expand=True)
        PillButton(au_row, i18n.t("common.save"), command=self._save_automation,
                   height=28, variant="soft", font=theme.font(8, "bold")).pack(side="left")
        PillButton(au_row, i18n.t("common.test"), command=self._test_automation,
                   height=28, variant="ghost", font=theme.font(8, "bold")).pack(side="left", padx=(6, 0))
        self.automation_seg = self._segment_row(
            auto_sec, i18n.t("settings.automation_severity"),
            [("minor", i18n.t("settings.sev_all")), ("moderate", i18n.t("settings.sev_moderate")),
             ("severe", i18n.t("settings.sev_severe")), ("extreme", i18n.t("settings.sev_extreme"))],
            str(auto_cfg.get("min_severity") or "severe"), self._set_automation_severity)
        self.automation_status = label(auto_sec.content, "", 8, fg=theme.MUTED,
                                       bg=auto_sec.fill, wraplength=760, justify="left")
        self.automation_status.pack(anchor="w", pady=(6, 0))

        # ---------------- phone view
        ph_cfg = self.app.settings.get("phone_view", {}) or {}
        ph_sec = Section(wrap, i18n.t("settings.phone_view"), i18n.t("settings.phone_view_note"),
                         "phone", "#B98CFF")
        ph_sec.pack(fill="x", pady=(0, 12))
        self.phone_toggle = self._toggle_row(ph_sec, i18n.t("settings.phone_enabled"),
                                             bool(ph_cfg.get("enabled")),
                                             self._set_phone_enabled)
        ph_row = tk.Frame(ph_sec.content, bg=ph_sec.fill)
        ph_row.pack(fill="x", pady=(6, 0))
        label(ph_row, i18n.t("settings.phone_port"), 8, fg=theme.MUTED,
              bg=ph_sec.fill).pack(side="left")
        self.phone_port_var = tk.StringVar(value=str(int(ph_cfg.get("port") or 8765)))
        tk.Entry(ph_row, textvariable=self.phone_port_var, width=7, bg=theme.CARD_HI,
                 fg=theme.TEXT, insertbackground=theme.ACCENT, relief="flat",
                 highlightthickness=1, highlightbackground=theme.BORDER,
                 highlightcolor=theme.ACCENT, font=theme.font(9), justify="center").pack(
            side="left", padx=(8, 8))
        PillButton(ph_row, i18n.t("common.save"), command=self._save_phone_port,
                   height=28, variant="soft", font=theme.font(8, "bold")).pack(side="left")
        self.phone_copy_btn = PillButton(ph_row, i18n.t("settings.phone_copy"),
                                         command=self._copy_phone_url, height=28,
                                         variant="ghost", font=theme.font(8, "bold"))
        self.phone_copy_btn.pack(side="left", padx=(6, 0))
        self.phone_status = label(ph_sec.content, "", 8, fg=theme.MUTED, bg=ph_sec.fill,
                                  wraplength=760, justify="left")
        self.phone_status.pack(anchor="w", pady=(6, 0))
        self.phone_url_label = label(ph_sec.content, "", 8, "bold", theme.ACCENT,
                                     bg=ph_sec.fill, wraplength=760, justify="left")
        self.phone_url_label.pack(anchor="w", pady=(2, 0))
        self.qr_label = tk.Label(ph_sec.content, text="", bg=ph_sec.fill, fg=theme.MUTED)
        self.qr_label.pack(anchor="w", pady=(8, 0))
        self._qr_photo = None
        self._qr_url = ""
        label(ph_sec.content, i18n.t("settings.phone_note"), 7, fg=theme.MUTED_DIM,
              bg=ph_sec.fill, wraplength=760, justify="left").pack(anchor="w", pady=(2, 0))

        # ---------------- windows and app
        win = Section(wrap, i18n.t("settings.windows"), "", "settings", "#5FD3C4")
        win.pack(fill="x", pady=(0, 12))
        self.win_section = win
        autostart_on = autostart.enabled()
        self.autostart_toggle = self._toggle_row(
            win, i18n.t("settings.autostart"), autostart_on, self._set_autostart)
        self.autostart_note = label(win.content, i18n.t("settings.autostart_note"), 8,
                                    fg=theme.MUTED_DIM, bg=win.fill, wraplength=720,
                                    justify="left")
        self.autostart_note.pack(anchor="w", pady=(0, 2))
        self.autostart_status = label(win.content, "", 8, fg=theme.WARN, bg=win.fill,
                                      wraplength=720, justify="left")
        self.autostart_status.pack(anchor="w", pady=(0, 2))
        if autostart_on and not autostart.admin_enabled():
            self.autostart_status.config(text=i18n.t("settings.autostart_legacy"))
        self.mini_toggle = self._toggle_row(
            win, i18n.t("settings.mini"),
            bool((self.app.settings.get("mini", {}) or {}).get("on")), self._set_mini)
        up_row = tk.Frame(win.content, bg=win.fill)
        up_row.pack(fill="x", pady=(8, 0))
        label(up_row, i18n.t("settings.updates"), 9, "bold", theme.TEXT,
              bg=win.fill).pack(side="left")
        self.update_toggle = Toggle(up_row,
                                    bool((self.app.settings.get("updates", {}) or {}).get("check", True)),
                                    self._set_update_check, bg=win.fill)
        self.update_toggle.pack(side="left", padx=(8, 0))
        self.update_check_btn = PillButton(up_row, i18n.t("update.check"),
                                           command=self._check_updates, height=30,
                                           variant="soft", font=theme.font(8, "bold"))
        self.update_check_btn.pack(side="right")
        self.install_btn = PillButton(up_row, i18n.t("update.install"),
                                      command=self._install_update, height=30,
                                      variant="primary", font=theme.font(8, "bold"))
        self.update_note = label(win.content, "", 8, fg=theme.MUTED, bg=win.fill)
        self.update_note.pack(anchor="w", pady=(4, 0))
        self.update_link = tk.Label(win.content, text=i18n.t("update.open"),
                                    font=theme.font(8, "bold"), fg=theme.ACCENT, bg=win.fill,
                                    cursor="hand2")
        self.update_link.bind("<Button-1>", self._open_release)
        label(win.content, i18n.t("settings.update_note"), 8, fg=theme.MUTED_DIM,
              bg=win.fill).pack(anchor="w", pady=(2, 0))
        snooze_row = tk.Frame(win.content, bg=win.fill)
        snooze_row.pack(fill="x", pady=(8, 0))
        PillButton(snooze_row, i18n.t("tray.snooze"), command=lambda: self.app.snooze(3600),
                   height=30, variant="ghost", font=theme.font(8, "bold")).pack(side="left")

        # ---------------- about
        about = Section(wrap, i18n.t("settings.about"), i18n.t("settings.about_note"), "shield", theme.OK)
        about.pack(fill="x", pady=(0, 12))
        for line in config.SOURCE_LINES:
            label(about.content, "· " + line, 8, fg=theme.MUTED, bg=about.fill,
                  justify="left").pack(anchor="w", pady=1)
        btn_row = tk.Frame(about.content, bg=about.fill)
        btn_row.pack(fill="x", pady=(10, 0))
        PillButton(btn_row, i18n.t("settings.open_folder"), command=self._open_folder, height=30,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="left")
        PillButton(btn_row, i18n.t("settings.whats_new"),
                   command=lambda: self.app.go_to("changelog"), height=30,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="left", padx=8)
        PillButton(btn_row, i18n.t("settings.run_setup"), command=self._rerun_setup, height=30,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="right")
        data_row = tk.Frame(about.content, bg=about.fill)
        data_row.pack(fill="x", pady=(8, 0))
        PillButton(data_row, i18n.t("settings.export"), command=self._export_settings,
                   height=30, variant="ghost", font=theme.font(8, "bold")).pack(side="left")
        PillButton(data_row, i18n.t("settings.import"), command=self._import_settings,
                   height=30, variant="ghost", font=theme.font(8, "bold")).pack(side="left", padx=8)
        PillButton(data_row, i18n.t("alerts.export_diary"), command=self._export_diary,
                   height=30, variant="ghost", font=theme.font(8, "bold")).pack(side="left")
        diag_row = tk.Frame(about.content, bg=about.fill)
        diag_row.pack(fill="x", pady=(8, 0))
        self.diagnostics_btn = PillButton(diag_row, i18n.t("settings.diagnostics"),
                                          command=self._copy_diagnostics, height=30,
                                          variant="ghost", font=theme.font(8, "bold"))
        self.diagnostics_btn.pack(side="left")
        PillButton(diag_row, i18n.t("settings.reset"), command=self._reset_app,
                   height=30, variant="danger", font=theme.font(8, "bold")).pack(side="right")
        license_line = tk.Label(about.content, text=i18n.t("settings.license"),
                                font=theme.font(7), fg=theme.ACCENT, bg=about.fill,
                                cursor="hand2", anchor="w")
        license_line.pack(anchor="w", pady=(8, 0))
        license_line.bind("<Button-1>", lambda e: webbrowser.open(
            "https://github.com/MeltdownCore/weather-alert-monitor/blob/main/LICENCE.txt"))
        label(about.content, i18n.t("settings.version_line", version=config.VERSION,
                                     built=config.BUILD_DATE, folder=config.DATA_DIR), 7,
              fg=theme.MUTED_DIM, bg=about.fill).pack(anchor="w", pady=(2, 0))

        self.refresh_ui()
        self.after(300, self.scroll.bind_children_wheel)

    # ------------------------------------------------------------------ helpers
    def _segment_row(self, section, title, options, value, command):
        row = tk.Frame(section.content, bg=section.fill)
        row.pack(fill="x", pady=4)
        label(row, title, 9, fg=theme.TEXT_SOFT, bg=section.fill).pack(side="left")
        seg = Segmented(row, options, value, command, bg=section.fill, height=30,
                        font=theme.font(8, "bold"))
        seg.pack(side="right")
        return seg

    def _toggle_row(self, section, title, value, command):
        row = tk.Frame(section.content, bg=section.fill)
        row.pack(fill="x", pady=4)
        label(row, title, 9, fg=theme.TEXT_SOFT, bg=section.fill).pack(side="left")
        toggle = Toggle(row, value, command, bg=section.fill)
        toggle.pack(side="right")
        return toggle

    # ------------------------------------------------------------------ actions
    def _set_temp_unit(self, value):
        self.app.settings.set("units.temp", value)
        self.app.settings.save()
        self.app._broadcast()

    def _set_wind_unit(self, value):
        self.app.settings.set("units.wind", value)
        self.app.settings.save()
        self.app._broadcast()

    def _set_pressure_unit(self, value):
        self.app.settings.set("units.pressure", value)
        self.app.settings.save()
        self.app._broadcast()

    def _set_refresh(self, value):
        self.app.settings.set("refresh_minutes", int(value))
        self.app.settings.save()
        self.app.next_refresh_at = time.time() + self.app.settings.refresh_seconds()
        self.refresh_ui()

    def _set_notifications(self, value):
        self.app.settings.set("notifications", value)
        self.app.settings.save()

    def _set_flag(self, key, value):
        self.app.settings.set(key, value)
        self.app.settings.save()

    def _set_ack_enabled(self, value):
        cfg = dict(self.app.settings.get("alert_ack", {}) or {})
        cfg["enabled"] = bool(value)
        self.app.settings.set("alert_ack", cfg)
        self.app.settings.save()

    def _open_map_picker(self):
        from .map_picker import MapPickerDialog
        MapPickerDialog(self, self.app, initial_place=self.app.settings.place,
                        on_pick=self._apply_place)

    def _set_min_severity(self, value):
        self.app.settings.set("notify_min_severity", value)
        self.app.settings.save()

    def _set_sound_level(self, value):
        self.app.settings.set("sound_min_severity", value)
        self.app.settings.save()

    def _set_cooldown(self, value):
        self.app.settings.set("notify_cooldown_minutes", int(value))
        self.app.settings.save()

    def _set_motion(self, value):
        self.app.settings.set("reduce_motion", value == "reduced")
        self.app.settings.save()
        self.app.set_reduce_motion(value == "reduced")

    def _set_colorblind(self, value):
        radar_cfg = dict(self.app.settings.get("radar", {}) or {})
        radar_cfg["colorblind"] = bool(value)
        self.app.settings.set("radar", radar_cfg)
        self.app.settings.save()
        self.app._broadcast()

    # ------------------------------------------------------------ station / automation / phone
    def _set_station_enabled(self, value):
        cfg = dict(self.app.settings.get("station", {}) or {})
        cfg["enabled"] = bool(value)
        self.app.settings.set("station", cfg)
        self.app.settings.save()
        self._update_station_status()
        if value:
            self._save_station(quiet=True)
        try:
            self.app.request_refresh()
        except Exception:
            pass

    def _save_station(self, quiet=False):
        cfg = dict(self.app.settings.get("station", {}) or {})
        source = self.station_var.get().strip()
        cfg["source"] = source
        self.app.settings.set("station", cfg)
        self.app.settings.save()
        self._update_station_status()
        if source and (not quiet or cfg.get("enabled")):
            try:
                self.app.request_refresh()
            except Exception:
                pass
        elif not source and not quiet:
            self.station_status.config(text=i18n.t("station.need_source"), fg=theme.WARN)

    def _update_station_status(self):
        if not hasattr(self, "station_status"):
            return
        cfg = self.app.settings.get("station", {}) or {}
        if not cfg.get("enabled"):
            self.station_status.config(text=i18n.t("station.off"), fg=theme.MUTED)
            return
        if not str(cfg.get("source") or "").strip():
            self.station_status.config(text=i18n.t("station.need_source"), fg=theme.WARN)
            return
        data = getattr(self.app, "station_data", None)
        if not isinstance(data, dict):
            self.station_status.config(text=i18n.t("station.waiting"), fg=theme.MUTED)
            return
        if data.get("ok") is False:
            self.station_status.config(text=i18n.t("station.error_detail",
                                                  error=str(data.get("error") or "?")[:200]),
                                       fg=theme.WARN)
            return
        summary = station.station_summary(data, self.app.settings.temp_unit(),
                                          self.app.settings.wind_unit())
        tag = i18n.t("station.fresh") if station.is_fresh(data) else i18n.t("station.stale")
        self.station_status.config(text=f"{tag}: {summary or i18n.t('station.no_values')}",
                                   fg=theme.OK if station.is_fresh(data) else theme.WARN)

    def _test_station(self):
        source = self.station_var.get().strip()
        if not source:
            self.station_status.config(text=i18n.t("station.need_source"), fg=theme.WARN)
            return
        self.station_status.config(text=i18n.t("station.testing"), fg=theme.MUTED)

        def work():
            data = station.fetch_station(source, timeout=6.0)
            self._ui(lambda: self._station_test_done(data))

        threading.Thread(target=work, daemon=True).start()

    def _station_test_done(self, data):
        if not data.get("ok"):
            self.station_status.config(text=i18n.t("station.error_detail",
                                                  error=str(data.get("error") or "?")[:200]),
                                       fg=theme.WARN)
            return
        summary = station.station_summary(data, self.app.settings.temp_unit(),
                                          self.app.settings.wind_unit())
        self.station_status.config(text=i18n.t("station.test_ok", summary=summary or "—"),
                                   fg=theme.OK)

    def _set_automation_enabled(self, value):
        cfg = dict(self.app.settings.get("automation", {}) or {})
        cfg["enabled"] = bool(value)
        self.app.settings.set("automation", cfg)
        self.app.settings.save()

    def _save_automation(self, quiet=False):
        cfg = dict(self.app.settings.get("automation", {}) or {})
        url = self.automation_var.get().strip()
        if url:
            ok, detail = automation.validate_url(url)
            if not ok:
                self.automation_status.config(text=detail, fg=theme.WARN)
                return
        cfg["url"] = url
        self.app.settings.set("automation", cfg)
        self.app.settings.save()
        if not quiet:
            self.automation_status.config(
                text=i18n.t("automation.saved") if url else "", fg=theme.OK)

    def _set_automation_severity(self, value):
        cfg = dict(self.app.settings.get("automation", {}) or {})
        cfg["min_severity"] = value
        self.app.settings.set("automation", cfg)
        self.app.settings.save()

    def _test_automation(self):
        cfg = dict(self.app.settings.get("automation", {}) or {})
        url = self.automation_var.get().strip()
        ok, detail = automation.validate_url(url)
        if not ok:
            self.automation_status.config(text=detail, fg=theme.WARN)
            return
        cfg["url"] = url
        self.app.settings.set("automation", cfg)
        self.app.settings.save()
        self.automation_status.config(text=i18n.t("automation.sending"), fg=theme.MUTED)

        def work():
            sent, result = automation.send_test(url)
            self._ui(lambda: self._automation_test_done(sent, result))

        threading.Thread(target=work, daemon=True).start()

    def _automation_test_done(self, ok, detail):
        if ok:
            self.automation_status.config(text=i18n.t("automation.test_ok"), fg=theme.OK)
        else:
            self.automation_status.config(text=i18n.t("automation.test_failed", error=str(detail)[:160]),
                                          fg=theme.WARN)

    def _set_phone_enabled(self, value):
        cfg = dict(self.app.settings.get("phone_view", {}) or {})
        cfg["enabled"] = bool(value)
        self.app.settings.set("phone_view", cfg)
        self.app.settings.save()
        try:
            self.app._sync_phone_view()
        except Exception as exc:
            self.phone_status.config(text=str(exc), fg=theme.WARN)
        self._refresh_phone()

    def _save_phone_port(self, quiet=False):
        cfg = dict(self.app.settings.get("phone_view", {}) or {})
        try:
            port = int(str(self.phone_port_var.get()).strip())
            if not 1024 <= port <= 65535:
                raise ValueError
        except ValueError:
            self.phone_status.config(text=i18n.t("settings.phone_bad_port"), fg=theme.WARN)
            return
        cfg["port"] = port
        self.app.settings.set("phone_view", cfg)
        self.app.settings.save()
        try:
            self.app._sync_phone_view()
        except Exception:
            pass
        self._refresh_phone()

    def _copy_phone_url(self):
        server = getattr(self.app, "phone_server", None)
        if server is None or not server.is_running():
            return
        url = server.url()
        try:
            self.clipboard_clear()
            self.clipboard_append(url)
            self.update_idletasks()
            self.phone_status.config(text=i18n.t("settings.phone_copied"), fg=theme.OK)
        except Exception:
            pass

    def _refresh_phone(self):
        if not hasattr(self, "phone_status"):
            return
        cfg = self.app.settings.get("phone_view", {}) or {}
        if not cfg.get("enabled"):
            self.phone_status.config(text=i18n.t("settings.phone_off"), fg=theme.MUTED)
            self.phone_url_label.config(text="")
            self.qr_label.config(image="", text="")
            self._qr_photo = None
            self._qr_url = ""
            return
        server = getattr(self.app, "phone_server", None)
        if server is None or not server.is_running():
            error = getattr(server, "error", "") if server is not None else ""
            self.phone_status.config(
                text=i18n.t("settings.phone_failed",
                            error=str(error or i18n.t("settings.port_in_use"))[:160]),
                fg=theme.WARN)
            self.phone_url_label.config(text="")
            self.qr_label.config(image="", text="")
            self._qr_photo = None
            self._qr_url = ""
            return
        url = server.url()
        self.phone_status.config(text=i18n.t("settings.phone_running"), fg=theme.OK)
        self.phone_url_label.config(text=url)
        if url != self._qr_url:
            try:
                from PIL import ImageTk
                image = qr.qr_image(url, box_size=3, border=2)
                self._qr_photo = ImageTk.PhotoImage(image)
                self.qr_label.config(image=self._qr_photo, text="")
                self._qr_url = url
            except Exception as exc:
                self.qr_label.config(image="", text=str(exc))

    def _update_automation_status(self):
        if not hasattr(self, "automation_status"):
            return
        cfg = self.app.settings.get("automation", {}) or {}
        if cfg.get("enabled") and str(cfg.get("url") or "").strip():
            ok, detail = automation.validate_url(str(cfg.get("url")))
            if ok:
                self.automation_status.config(text=i18n.t("automation.ready"), fg=theme.OK)
            else:
                self.automation_status.config(text=detail, fg=theme.WARN)
        elif not str(cfg.get("url") or "").strip():
            self.automation_status.config(text=i18n.t("automation.off"), fg=theme.MUTED)

    def _pick_theme(self, key):
        if key == "custom":
            self._open_custom()
            return
        self.app.apply_theme(key)

    def _open_custom(self):
        CustomThemeDialog(self.app, lambda custom: self.app.apply_theme("custom", custom))

    def _set_volume(self, value):
        self.app.settings.set("sound_volume", int(value))
        self.app.settings.save()
        code = sounds.effective_tone_country(self.app.settings)
        path = sounds.resolve_sound("flood", self.app.settings)
        if path:
            sounds.player().play_file(path, volume=int(value))
        self.emergency_note.config(
            text=i18n.t("settings.volume_tone", value=value,
                        code=code or i18n.t("settings.generic_lower")),
            fg=theme.ACCENT2)

    def _set_emergency(self, value):
        self.app.settings.set("emergency_tone", bool(value))
        self.app.settings.save()
        self._update_emergency_note()
        for row in self.sound_rows:
            row.update_status()

    def _test_emergency(self):
        # Same chain as a real alert: your file, then the country tone, then the built-in tone.
        path = sounds.resolve_sound("flood", self.app.settings)
        if path is None:
            self.emergency_note.config(text=i18n.t("settings.sound_off_test"), fg=theme.WARN)
            return
        played = sounds.player().play_file(
            path, volume=int(self.app.settings.get("sound_volume", 85)))
        if path.name.startswith("emergency_"):
            code = sounds.effective_tone_country(self.app.settings)
            text = (i18n.t("settings.playing_country_tone", style=sounds.tone_style(code))
                    if code else i18n.t("settings.playing_generic_tone"))
        elif path.name.startswith("user_"):
            text = i18n.t("settings.playing_own_file")
        else:
            text = i18n.t("settings.playing_builtin")
        self.emergency_note.config(
            text=text if played else i18n.t("settings.sound_not_started"),
            fg=theme.OK if played else theme.WARN)

    def _update_emergency_note(self):
        code = sounds.effective_tone_country(self.app.settings)
        override = str(self.app.settings.get("tone_override", "") or "").upper()
        on = self.app.settings.get("emergency_tone", True)
        if not on:
            text = i18n.t("settings.tone_off_note")
        elif not code:
            text = i18n.t("settings.generic_tone")
        elif override:
            text = i18n.t("settings.tone_line_custom", code=code,
                           style=sounds.tone_style(code))
        else:
            text = i18n.t("settings.tone_line", code=code, style=sounds.tone_style(code))
        self.emergency_note.config(text=text, fg=theme.ACCENT2 if on else theme.MUTED)
        if hasattr(self, "tone_note"):
            self._update_tone_note()

    def _test(self):
        ok, _ = toasts.show_toast_verbose(
            i18n.t("toast.test_title"), i18n.t("settings.test_toast_body"))
        toast_note = "" if ok else i18n.t("settings.toast_blocked") + " · "
        if not self.app.settings.get("sound_enabled", True):
            self.status_note.config(text=toast_note + i18n.t("settings.sound_off_hint"),
                                    fg=theme.WARN)
            return
        code = sounds.effective_tone_country(self.app.settings)
        path = sounds.resolve_sound("flood", self.app.settings)
        played = sounds.player().play_file(
            path, volume=int(self.app.settings.get("sound_volume", 85))) if path else False
        if not played:
            self.status_note.config(text=toast_note + i18n.t("settings.sound_not_started_lower"),
                                    fg=theme.WARN)
            return
        if path.name.startswith("emergency_"):
            sound_label = i18n.t("settings.sound_label_emergency",
                                 code=code or i18n.t("settings.generic_lower"))
        elif path.name.startswith("user_"):
            sound_label = i18n.t("settings.sound_label_user")
        else:
            sound_label = i18n.t("settings.sound_label_builtin")
        volume = int(self.app.settings.get("sound_volume", 85))
        self.status_note.config(
            text=toast_note + i18n.t("settings.playing_note", sound=sound_label,
                                     volume=volume),
            fg=theme.OK if ok else theme.WARN)

    # ------------------------------------------------------------ new settings
    def _set_language(self, value):
        self.app.set_language(value)

    def _set_language_name(self, name):
        code = self.language_names.get(name)
        if code and code != i18n.language():
            diagnostics.log("language", code=code)
            self.app.set_language(code)

    def _copy_diagnostics(self):
        diagnostics.log("diagnostics_copy")
        if diagnostics.copy_snapshot(self, app=self.app):
            self.status_note.config(text=i18n.t("settings.diagnostics_copied"), fg=theme.OK)
        else:
            self.status_note.config(text=i18n.t("settings.diagnostics_failed"), fg=theme.WARN)

    def _set_text_scale(self, value):
        self.app.set_text_scale(float(value))

    def _refresh_section(self, section):
        """Re-measure a card after its rows were added or removed."""
        if section is None:
            return

        def resize():
            try:
                if not section.winfo_exists():
                    return
                section.update_idletasks()
                section.refresh_height()
                section.update_idletasks()
                section.refresh_height()
            except tk.TclError:
                pass
        try:
            section.after(20, resize)
        except (tk.TclError, RuntimeError):
            pass

    def _render_places(self):
        for child in self.places_box.winfo_children():
            child.destroy()
        self._refresh_section(getattr(self, "places_section", None))
        active = self.app.settings.place_key(self.app.settings.place)
        places = self.app.settings.places
        if not places:
            label(self.places_box, i18n.t("settings.no_places_yet"), 8,
                  fg=theme.MUTED, bg=self.places_fill).pack(anchor="w")
            return
        for place in places:
            key = self.app.settings.place_key(place)
            row = tk.Frame(self.places_box, bg=self.places_fill)
            row.pack(fill="x", pady=2)
            actions = tk.Frame(row, bg=self.places_fill)
            actions.pack(side="right")
            PillButton(actions, i18n.t("common.remove"),
                       command=lambda k=key: self._remove_place(k), height=26,
                       variant="ghost", font=theme.font(8)).pack(side="right")
            if key == active:
                Chip(actions, i18n.t("place.active"), theme.OK, bg=self.places_fill,
                     height=22).pack(side="right", padx=6)
            else:
                PillButton(actions, i18n.t("place.use"),
                           command=lambda k=key: self._use_place(k), height=26,
                           variant="soft", font=theme.font(8, "bold")).pack(side="right", padx=6)
            info = tk.Frame(row, bg=self.places_fill)
            info.pack(side="left", fill="x", expand=True)
            label(info, place.get("name") or i18n.t("plans.place"), 9, "bold", theme.TEXT,
                  bg=self.places_fill).pack(anchor="w")
            detail = ", ".join(p for p in (place.get("admin1"), place.get("country")) if p)
            label(info, detail or "—", 8, fg=theme.MUTED, bg=self.places_fill).pack(anchor="w")

    def _use_place(self, key):
        self.app.switch_place(key)
        self._render_places()
        self.refresh_ui()

    def _remove_place(self, key):
        self.app.settings.remove_place(key)
        self.app.settings.save()
        self._render_places()
        self.refresh_ui()
        place = self.app.settings.place
        if place.get("lat") is not None:
            self.app.set_place(place)
        else:
            self.app.weather = None
            self.app.alerts = []
            self.app.place_data = {}
            self.app._update_clock()
            self.app._broadcast()

    def _set_notify_type(self, category, value):
        types = dict(self.app.settings.get("notify_types", {}) or {})
        types[category] = bool(value)
        self.app.settings.set("notify_types", types)
        self.app.settings.save()

    # ------------------------------------------------------------ custom rules
    def _wind_unit_label(self):
        return {"kmh": "km/h", "mph": "mph", "ms": "m/s", "kn": "kn"}.get(
            self.app.settings.wind_unit(), "km/h")

    def _rule_entry(self, parent, key, value):
        var = tk.StringVar(value=self._rule_display(key, value))
        entry = tk.Entry(parent, textvariable=var, width=7, bd=0, relief="flat",
                         bg=theme.CARD_HI, fg=theme.TEXT, insertbackground=theme.ACCENT,
                         font=theme.font(9), justify="center")
        entry.pack(side="left")
        entry.bind("<FocusOut>", lambda e: self._save_rule(key, var.get(), entry))
        entry.bind("<Return>", lambda e: self._save_rule(key, var.get(), entry))
        return entry

    def _rule_display(self, key, value):
        try:
            value = float(value or 0)
        except (TypeError, ValueError):
            value = 0.0
        if key == "wind":
            unit = self.app.settings.wind_unit()
            value /= {"kmh": 1.0, "mph": 1.609344, "ms": 3.6, "kn": 1.852}.get(unit, 1.0)
        elif key in ("heat", "cold") and self.app.settings.temp_unit() == "f":
            value = value * 9 / 5 + 32
        return f"{value:.0f}"

    def _save_rule(self, key, text, entry):
        rules = dict(self.app.settings.get("custom_rules", {}) or {})
        try:
            value = float(str(text).strip().replace(",", "."))
        except ValueError:
            entry.delete(0, "end")
            entry.insert(0, self._rule_display(key, rules.get(key, 0)))
            return
        if key == "wind":
            unit = self.app.settings.wind_unit()
            value *= {"kmh": 1.0, "mph": 1.609344, "ms": 3.6, "kn": 1.852}.get(unit, 1.0)
        elif key in ("heat", "cold") and self.app.settings.temp_unit() == "f":
            value = (value - 32) * 5 / 9
        value = max(-80.0, min(400.0, value))
        rules[key] = round(value, 1)
        self.app.settings.set("custom_rules", rules)
        self.app.settings.save()
        entry.delete(0, "end")
        entry.insert(0, self._rule_display(key, rules[key]))

    def _set_rules_enabled(self, value):
        rules = dict(self.app.settings.get("custom_rules", {}) or {})
        rules["enabled"] = bool(value)
        self.app.settings.set("custom_rules", rules)
        self.app.settings.save()

    # ------------------------------------------------------------ seasonal mute
    def _option_menu(self, parent, var, values, width=150):
        menu = tk.OptionMenu(parent, var, *values)
        menu.configure(bg=theme.CARD_HI, fg=theme.TEXT, activebackground=theme.ACCENT,
                       activeforeground=theme.ON_ACCENT, highlightthickness=0, bd=0,
                       font=theme.font(8), width=max(8, width // 9), anchor="w")
        menu["menu"].configure(bg=theme.CARD, fg=theme.TEXT, activebackground=theme.ACCENT,
                              activeforeground=theme.ON_ACCENT, bd=0)
        menu.pack(side="left")
        return menu

    def _render_mutes(self):
        for child in self.mute_box.winfo_children():
            child.destroy()
        self._refresh_section(getattr(self, "mute_section", None))
        mutes = dict(self.app.settings.get("mutes", {}) or {})
        today = date.today().isoformat()
        active = [(cat, until) for cat, until in mutes.items() if str(until) >= today]
        if not active:
            label(self.mute_box, i18n.t("mute.none"), 8, fg=theme.MUTED_DIM,
                  bg=self.mute_fill).pack(anchor="w")
            return
        for cat, until in active:
            row = tk.Frame(self.mute_box, bg=self.mute_fill)
            row.pack(fill="x", pady=1)
            name = config.NOTIFY_LABELS.get(cat, cat)
            label(row, i18n.t("mute.until", name=name, date=until), 8,
                  fg=theme.TEXT_SOFT, bg=self.mute_fill).pack(side="left")
            PillButton(row, i18n.t("mute.resume"), command=lambda c=cat: self._resume_mute(c),
                       height=24, variant="ghost",
                       font=theme.font(7, "bold")).pack(side="right")

    def _set_mute(self):
        label_text = self.mute_var.get()
        cat = next((c for c, name in self.mute_choices if name == label_text), "")
        if not cat:
            return
        raw = self.mute_date.get().strip()
        if raw:
            try:
                chosen = date.fromisoformat(raw)
            except ValueError:
                self.status_note.config(text=i18n.t("mute.bad_date"), fg=theme.WARN)
                return
            if chosen < date.today():
                self.status_note.config(text=i18n.t("mute.bad_date"), fg=theme.WARN)
                return
            until = chosen.isoformat()
        else:
            days = int(self.mute_days.value)
            until = (date.today() + timedelta(days=max(1, days) - 1)).isoformat()
        mutes = dict(self.app.settings.get("mutes", {}) or {})
        mutes[cat] = until
        self.app.settings.set("mutes", mutes)
        self.app.settings.save()
        self.mute_date.delete(0, "end")
        self._render_mutes()

    def _resume_mute(self, cat):
        mutes = dict(self.app.settings.get("mutes", {}) or {})
        mutes.pop(cat, None)
        self.app.settings.set("mutes", mutes)
        self.app.settings.save()
        self._render_mutes()

    # ------------------------------------------------------------ voice
    def _set_voice_enabled(self, value):
        rule = dict(self.app.settings.get("voice", {}) or {})
        rule["enabled"] = bool(value)
        self.app.settings.set("voice", rule)
        self.app.settings.save()

    def _set_voice_extreme(self, value):
        rule = dict(self.app.settings.get("voice", {}) or {})
        rule["extreme_only"] = bool(value)
        self.app.settings.set("voice", rule)
        self.app.settings.save()

    def _set_voice_rate(self, value):
        rule = dict(self.app.settings.get("voice", {}) or {})
        rule["rate"] = int(value)
        self.app.settings.set("voice", rule)
        self.app.settings.save()

    def _load_voices(self):
        self._voice_names = voice.list_voices()

    def _poll_voices(self):
        try:
            if self._voice_names is None:
                self.after(200, self._poll_voices)
                return
            self._fill_voices(self._voice_names)
        except tk.TclError:
            pass

    def _fill_voices(self, names):
        try:
            menu = self.voice_menu["menu"]
            menu.delete(0, "end")
            values = [i18n.t("voice.default")] + list(names)
            for name in values:
                menu.add_command(label=name, command=lambda v=name: self._set_voice_name(v))
            if self.voice_var.get() not in values:
                self.voice_var.set(values[0])
        except tk.TclError:
            pass

    def _set_voice_name(self, value):
        rule = dict(self.app.settings.get("voice", {}) or {})
        rule["name"] = "" if value == i18n.t("voice.default") else value
        self.app.settings.set("voice", rule)
        self.app.settings.save()
        self.voice_var.set(value)

    def _test_voice(self):
        rule = self.app.settings.get("voice", {}) or {}
        ok = voice.speak(voice.test_line(), int(rule.get("rate") or 0),
                         str(rule.get("name") or ""))
        self.voice_note.config(text=i18n.t("voice.playing") if ok else i18n.t("voice.failed"),
                               fg=theme.OK if ok else theme.WARN)

    # ------------------------------------------------------------ travel mode
    def _travel_signature(self):
        travel = self.app.settings.get("travel", {}) or {}
        active = self.app.settings.place_key(self.app.settings.place)
        keys = tuple(self.app.settings.place_key(p) for p in self.app.settings.places)
        return (travel.get("until"), travel.get("place_key"), active, keys)

    def _render_travel(self):
        self._travel_sig = self._travel_signature()
        for child in self.travel_box.winfo_children():
            child.destroy()
        self._refresh_section(getattr(self, "places_section", None))
        travel = self.app.settings.get("travel", {}) or {}
        if travel.get("until"):
            row = tk.Frame(self.travel_box, bg=self.places_fill)
            row.pack(fill="x", pady=2)
            label(row, i18n.t("travel.active", name=travel.get("name") or "—",
                              date=travel.get("until")), 8, fg=theme.ACCENT2,
                  bg=self.places_fill).pack(side="left")
            PillButton(row, i18n.t("travel.end"), command=self._end_travel, height=26,
                       variant="ghost", font=theme.font(8, "bold")).pack(side="right")
            return
        active = self.app.settings.place_key(self.app.settings.place)
        others = [p for p in self.app.settings.places
                  if self.app.settings.place_key(p) != active]
        if not others:
            label(self.travel_box, i18n.t("travel.need_place"), 8, fg=theme.MUTED_DIM,
                  bg=self.places_fill).pack(anchor="w", pady=(2, 0))
            return
        row = tk.Frame(self.travel_box, bg=self.places_fill)
        row.pack(fill="x", pady=2)
        label(row, i18n.t("travel.title"), 9, "bold", theme.TEXT,
              bg=self.places_fill).pack(side="left")
        self._travel_places = others
        labels = [(p.get("name") or i18n.t("plans.place"))
                  + (", " + p.get("country") if p.get("country") else "")
                  for p in others]
        self.travel_var = tk.StringVar(value=labels[0])
        self._option_menu(row, self.travel_var, labels, 170)
        self.travel_days = Segmented(row, [("3", i18n.t("settings.days_3")),
                                           ("7", i18n.t("settings.days_7")),
                                           ("14", i18n.t("settings.days_14"))],
                                     "7", bg=self.places_fill, height=26,
                                     font=theme.font(8, "bold"))
        self.travel_days.pack(side="left", padx=(6, 0))
        PillButton(row, i18n.t("travel.start"), command=self._start_travel, height=26,
                   variant="soft", font=theme.font(8, "bold")).pack(side="left", padx=(6, 0))

    def _start_travel(self):
        labels = [(p.get("name") or i18n.t("plans.place"))
                  + (", " + p.get("country") if p.get("country") else "")
                  for p in self._travel_places]
        try:
            index = labels.index(self.travel_var.get())
        except (ValueError, AttributeError):
            return
        place = self._travel_places[index]
        self.app.start_travel(self.app.settings.place_key(place), int(self.travel_days.value))
        self._render_places()
        self._render_travel()

    def _end_travel(self):
        self.app.end_travel()
        self._render_places()
        self._render_travel()

    def _export_diary(self):
        path = filedialog.asksaveasfilename(
            parent=self, title=i18n.t("alerts.export_diary"), defaultextension=".csv",
            initialfile="weather-diary.csv",
            filetypes=[("CSV", "*.csv"), (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            count = diary.export_csv(path)
            self.status_note.config(text=i18n.t("alerts.diary_saved", count=count), fg=theme.OK)
        except OSError as exc:
            self.status_note.config(text=str(exc), fg=theme.EXTREME)

    def _time_entry(self, parent, value, on_save):
        var = tk.StringVar(value=str(value))
        entry = tk.Entry(parent, textvariable=var, width=5, bd=0, relief="flat",
                         bg=theme.CARD_HI, fg=theme.TEXT, insertbackground=theme.ACCENT,
                         font=theme.font(9), justify="center")
        entry.pack(side="left")
        entry.bind("<FocusOut>", lambda e: on_save(var.get()))
        entry.bind("<Return>", lambda e: on_save(var.get()))
        return entry

    @staticmethod
    def _parse_time(text):
        try:
            parts = str(text).strip().split(":")
            if len(parts) != 2:
                return None
            hour, minute = int(parts[0]), int(parts[1])
            if 0 <= hour < 24 and 0 <= minute < 60:
                return f"{hour:02d}:{minute:02d}"
        except (TypeError, ValueError):
            return None
        return None

    def _save_quiet(self, key, text, entry):
        rule = dict(self.app.settings.get("quiet_hours", {}) or {})
        clean = self._parse_time(text)
        if clean is None:
            entry.delete(0, "end")
            entry.insert(0, rule.get(key, "22:00"))
            return
        rule[key] = clean
        self.app.settings.set("quiet_hours", rule)
        self.app.settings.save()

    def _set_quiet_enabled(self, value):
        rule = dict(self.app.settings.get("quiet_hours", {}) or {})
        rule["enabled"] = bool(value)
        self.app.settings.set("quiet_hours", rule)
        self.app.settings.save()

    def _set_quiet_extreme(self, value):
        rule = dict(self.app.settings.get("quiet_hours", {}) or {})
        rule["allow_extreme"] = bool(value)
        self.app.settings.set("quiet_hours", rule)
        self.app.settings.save()

    def _set_briefing_enabled(self, value):
        rule = dict(self.app.settings.get("briefing", {}) or {})
        rule["enabled"] = bool(value)
        self.app.settings.set("briefing", rule)
        self.app.settings.save()

    def _save_briefing(self, text):
        rule = dict(self.app.settings.get("briefing", {}) or {})
        clean = self._parse_time(text)
        if clean is None:
            self.brief_time.delete(0, "end")
            self.brief_time.insert(0, rule.get("time", "07:30"))
            return
        rule["time"] = clean
        self.app.settings.set("briefing", rule)
        self.app.settings.save()

    def _open_tone(self):
        ToneDialog(self.app, self._after_tone)

    def _after_tone(self):
        self._update_tone_note()
        for row in self.sound_rows:
            row.update_status()
        self._update_emergency_note()

    def _update_tone_note(self):
        if not hasattr(self, "tone_note"):
            return
        override = str(self.app.settings.get("tone_override", "") or "").upper()
        code = sounds.effective_tone_country(self.app.settings)
        if not code:
            text = i18n.t("settings.generic_tone")
        else:
            mode = (i18n.t("settings.override_custom", code=override) if override
                    else i18n.t("common.auto"))
            text = i18n.t("settings.tone_mode_line", mode=mode, style=sounds.tone_style(code))
        self.tone_note.config(text=text)

    def _set_autostart(self, value):
        if getattr(self, "_autostart_busy", False):
            try:
                self.autostart_toggle.set(autostart.enabled())
            except tk.TclError:
                pass
            return
        self._autostart_busy = True
        try:
            self.autostart_status.config(text=i18n.t("settings.autostart_wait"),
                                         fg=theme.ACCENT2)
        except tk.TclError:
            self._autostart_busy = False
            return
        threading.Thread(target=self._autostart_worker, args=(bool(value),),
                         daemon=True).start()

    def _autostart_worker(self, want):
        try:
            result = autostart.apply_enabled(want)
        except Exception:
            result = autostart.FAILED
        try:
            actual = autostart.enabled()
            admin = bool(actual and autostart.admin_enabled())
        except Exception:
            actual, admin = False, False
        self._ui(lambda: self._autostart_done(result, actual, admin))

    def _autostart_done(self, result, actual, admin):
        self._autostart_busy = False
        self.app.settings.set("autostart", bool(actual))
        self.app.settings.save()
        if result == autostart.NOT_ADMIN:
            text, color = i18n.t("settings.autostart_not_admin"), theme.WARN
        elif result == autostart.CANCELLED:
            text, color = i18n.t("settings.autostart_cancelled"), theme.WARN
        elif result != autostart.OK:
            text, color = i18n.t("settings.autostart_failed"), theme.WARN
        elif actual:
            if admin:
                text, color = i18n.t("settings.autostart_ready"), theme.OK
            else:
                text, color = i18n.t("settings.autostart_legacy"), theme.WARN
        else:
            text, color = "", theme.MUTED
        try:
            self.autostart_toggle.set(bool(actual))
            self.autostart_status.config(text=text, fg=color)
        except tk.TclError:
            pass

    def _set_mini(self, value):
        on = bool((self.app.settings.get("mini", {}) or {}).get("on"))
        if bool(value) != on:
            self.app.toggle_mini()

    def _set_update_check(self, value):
        updates = dict(self.app.settings.get("updates", {}) or {})
        updates["check"] = bool(value)
        self.app.settings.set("updates", updates)
        self.app.settings.save()

    def _check_updates(self):
        if self._installing:
            return
        self.update_note.config(text=i18n.t("settings.checking"), fg=theme.MUTED)
        self._set_link(False)
        self.install_btn.pack_forget()
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _set_link(self, visible):
        """Keep the release link directly under the update note."""
        if visible:
            self.update_link.pack(anchor="w", pady=(2, 0), after=self.update_note)
        else:
            self.update_link.pack_forget()
        self.after_idle(self._resize_card)

    def _resize_card(self):
        try:
            self.update_idletasks()
            self.win_section.refresh_height()
        except tk.TclError:
            pass

    def _update_worker(self):
        result = updater.check()
        self._ui(lambda: self._show_update(result))

    def _show_update(self, result):
        self._update_result = result
        self._update_asset = None
        self.install_btn.pack_forget()
        self._set_link(False)
        if not result.get("ok"):
            self.update_note.config(text=i18n.t("update.failed"), fg=theme.WARN)
            return
        if result.get("newer"):
            version = result.get("version")
            self.update_note.config(text=i18n.t("update.found", version=version),
                                    fg=theme.ACCENT)
            self._release_url = result.get("url") or config.GITHUB_URL
            self._set_link(True)
            asset = updater.pick_installer(result.get("release") or {})
            if asset is not None:
                self._update_asset = asset
                self.install_btn.set_text(i18n.t("update.install"))
                self.install_btn.pack(side="right", padx=(0, 8))
        else:
            self.update_note.config(text=i18n.t("update.none", version=config.VERSION),
                                    fg=theme.OK)

    def _install_update(self):
        if self._installing:
            return
        result = self._update_result or {}
        asset = self._update_asset
        if not result.get("newer") or not asset:
            return
        if not config.is_frozen():
            self.update_note.config(text=i18n.t("update.only_exe"), fg=theme.WARN)
            self._set_link(True)
            return
        target = updater.exe_path()
        if target is None or not updater.can_replace(target):
            self.update_note.config(text=i18n.t("update.not_writable"), fg=theme.WARN)
            self._set_link(True)
            return
        self._installing = True
        self.install_btn.set_text(i18n.t("update.downloading_short"))
        self._set_link(False)
        self._install_progress(0)
        threading.Thread(target=self._install_worker, args=(asset, result),
                         daemon=True).start()

    def _install_worker(self, asset, result):
        version = str(result.get("version") or "")
        dest = updater.UPDATE_DIR / f"WeatherAlertMonitor-{version or 'new'}.exe"
        last = [0.0]

        def progress(done, total):
            now = time.time()
            if now - last[0] < 0.2:
                return
            last[0] = now
            percent = int(done * 100 / total) if total else 0
            self._ui(lambda: self._install_progress(percent))

        try:
            checksum = updater.fetch_checksum(result.get("release") or {},
                                               str(asset.get("name") or "WeatherAlertMonitor.exe"))
            path = updater.download_asset(asset, dest, progress)
            ok, detail = updater.verify_exe(path, version, int(asset.get("size") or 0),
                                             checksum)
            if not ok:
                raise updater.UpdateError(detail)
        except Exception as exc:
            message = str(exc) or "download failed"
            self._ui(lambda: self._install_failed(message))
            return
        self._ui(lambda: self._install_ready(path, result))

    def _ui(self, callback):
        """Run callback on the Tk main thread from a worker thread."""
        def run():
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            callback()
        post = getattr(self.app, "post_ui", None)
        if callable(post):
            post(run)
            return
        try:
            self.after(0, run)
        except (tk.TclError, RuntimeError):
            pass

    def _install_progress(self, percent):
        version = (self._update_result or {}).get("version", "")
        try:
            self.update_note.config(
                text=i18n.t("update.downloading", version=version, percent=percent),
                fg=theme.ACCENT)
        except tk.TclError:
            pass

    def _install_ready(self, path, result):
        version = str(result.get("version") or "")
        target = updater.exe_path()
        if target is None:
            self._install_failed("not running from the exe")
            return
        try:
            updater.start_apply(path, target)
        except (OSError, updater.UpdateError) as exc:
            self._install_failed(str(exc))
            return
        updates = dict(self.app.settings.get("updates", {}) or {})
        updates["pending"] = version
        self.app.settings.set("updates", updates)
        self.app.settings.save()
        self.update_note.config(text=i18n.t("update.restarting", version=version), fg=theme.OK)
        self.install_btn.pack_forget()
        self.app.after(600, self.app.on_close)

    def _install_failed(self, reason):
        self._installing = False
        updater.log_event(f"install failed: {reason}")
        try:
            self.install_btn.set_text(i18n.t("update.install"))
        except tk.TclError:
            pass
        self.update_note.config(text=i18n.t("update.install_failed"), fg=theme.WARN)
        self._set_link(True)

    def _open_release(self, _event=None):
        try:
            webbrowser.open(getattr(self, "_release_url", "") or config.GITHUB_URL)
        except Exception:
            pass

    def _export_settings(self):
        path = filedialog.asksaveasfilename(
            parent=self, title=i18n.t("settings.export"), defaultextension=".json",
            initialfile="weather-monitor-settings.json",
            filetypes=[("JSON", "*.json"), (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self.app.settings.data, indent=2,
                                             ensure_ascii=False), encoding="utf-8")
            self.status_note.config(text=i18n.t("settings.exported"), fg=theme.OK)
        except OSError as exc:
            self.status_note.config(text=str(exc), fg=theme.EXTREME)

    def _import_settings(self):
        path = filedialog.askopenfilename(
            parent=self, title=i18n.t("settings.import"),
            filetypes=[("JSON", "*.json"), (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(i18n.t("settings.not_settings_file"))
        except (OSError, ValueError) as exc:
            messagebox.showerror(i18n.t("settings.import"), str(exc), parent=self)
            return
        self.app.settings.data = _merge(config.DEFAULT_SETTINGS, data)
        self.app.settings.save()
        i18n.set_language(self.app.settings.get("language", "en"))
        theme.set_font_scale(self.app.settings.get("text_scale", 1.0))
        theme.set_reduce_motion(self.app.settings.get("reduce_motion", False))
        theme.apply(self.app.settings.get("theme", "graphite"),
                    self.app.settings.get("theme_custom", {}) or {})
        messagebox.showinfo(i18n.t("settings.import"), i18n.t("settings.imported"), parent=self)
        self.app.rebuild_shell("settings")

    def _reset_app(self):
        if not messagebox.askyesno(i18n.t("settings.reset"), i18n.t("settings.reset_ask"),
                                   parent=self):
            return
        if not autostart.set_enabled(False):
            messagebox.showwarning(i18n.t("settings.reset"),
                                   i18n.t("settings.reset_autostart_failed"), parent=self)
            return
        app = self.app
        app._closing = True
        try:
            app.settings.path.unlink(missing_ok=True)
        except OSError:
            pass
        clear_history()
        clear_notification_log()
        diary.clear()
        shutil.rmtree(config.SOUND_DIR, ignore_errors=True)
        shutil.rmtree(config.CACHE_DIR, ignore_errors=True)
        for folder in (config.SOUND_DIR, config.CACHE_DIR, config.TILE_DIR, config.LOG_DIR):
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        try:
            if app.tray is not None:
                app.tray.stop()
        except Exception:
            pass
        app.sound_player_stop()
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, *sys.argv]

        def relaunch():
            try:
                subprocess.Popen(cmd)
            except OSError:
                pass

        # Wait for this process to exit and release the single-instance mutex.
        threading.Timer(1.5, relaunch).start()
        app.destroy()

    def _open_folder(self):
        try:
            os.startfile(str(config.DATA_DIR))
        except Exception:
            pass

    def _rerun_setup(self):
        self.app.settings.set("setup_complete", False)
        self.app.settings.save()
        if self.app.shell:
            self.app.shell.destroy()
            self.app.shell = None
        self.app.pages.clear()
        self.app.current_page = None
        self.app.show_welcome()

    # ------------------------------------------------------------------ search
    def do_search(self):
        query = self.search_var.get().strip()
        self._search_token += 1
        token = self._search_token
        if len(query) < 2:
            self._show_results([], i18n.t("settings.search_min"), theme.WARN)
            return
        self._show_results([], i18n.t("settings.searching", query=query))
        threading.Thread(target=self._search_worker, args=(query, token), daemon=True).start()

    def _search_worker(self, query, token=None):
        try:
            results = api.geocode(query, count=6, language=i18n.language())
        except Exception:
            results = []
        self._ui(lambda: self._search_done(token, results))

    def _search_done(self, token, results):
        if token is not None and token != self._search_token:
            return
        self._show_results(results, i18n.t("settings.no_place"), theme.WARN)

    def detect(self):
        self._search_token += 1
        token = self._search_token
        self._show_results([], i18n.t("settings.locating"))
        threading.Thread(target=self._detect_worker, args=(token,), daemon=True).start()

    def _detect_worker(self, token=None):
        place = api.locate_by_ip()
        self._ui(lambda: self._detect_done(token, place))

    def _detect_done(self, token, place):
        if token is not None and token != self._search_token:
            return
        self._detected(place)

    def _detected(self, place):
        if not place:
            self._show_results([], i18n.t("settings.detect_failed"), theme.WARN)
            return
        self._apply_place(place)

    def _show_results(self, results, message="", color=None):
        if not self.results_box.winfo_manager():
            self.results_box.pack(fill="x", pady=(6, 0))
        for child in self.results_box.winfo_children():
            child.destroy()
        if message and not results:
            label(self.results_box, message, 8, fg=color or theme.MUTED,
                  bg=self.results_box["bg"]).pack(anchor="w")
        for place in results:
            row = ResultRow(self.results_box, place, self._apply_place)
            row.pack(fill="x", pady=1)
        self._refresh_section(self.location_section)

    def _apply_place(self, place):
        self._search_token += 1
        self.app.set_place(place)
        self.search_var.set("")
        for child in self.results_box.winfo_children():
            child.destroy()
        self._refresh_section(self.location_section)
        self.refresh_ui()

    def refresh_ui(self):
        checked = self.app._checked_text() if hasattr(self.app, "_checked_text") else ""
        if checked:
            self.status_note.config(text=i18n.t("settings.last_checked", time=checked))
        place = self.app.settings.place
        if place.get("name"):
            detail = ", ".join([p for p in (place.get("admin1"), place.get("country")) if p])
            self.current_line.config(
                text=i18n.t("settings.monitoring", place=place['name'])
                     + (f" ({detail})" if detail else "")
                     + f"  ·  {place['lat']:.3f}, {place['lon']:.3f}"
            )
        else:
            self.current_line.config(text=i18n.t("settings.no_location_selected"))
        minutes = self.app.settings.get("refresh_minutes", 5)
        self.refresh_note.config(text=i18n.t("settings.refresh_note", minutes=minutes))
        self._update_emergency_note()
        self._update_tone_note()
        if hasattr(self, "motion_seg"):
            self.motion_seg.set("reduced" if self.app.settings.get("reduce_motion", False) else "full")
            self.sound_seg.set(str(self.app.settings.get("sound_min_severity", "severe")))
            self.cooldown_seg.set(str(int(self.app.settings.get("notify_cooldown_minutes", 30) or 0)))
        self._render_places()
        if self._travel_signature() != getattr(self, "_travel_sig", None):
            self._render_travel()
        self._update_station_status()
        self._update_automation_status()
        self._refresh_phone()

    def on_show(self):
        self.refresh_ui()

    def on_hide(self):
        pass

    def on_place_changed(self):
        self.refresh_ui()

    def refresh_data(self):
        self.refresh_ui()
