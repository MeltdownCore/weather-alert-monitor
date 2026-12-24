"""Small always-on-top weather card."""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from . import alert_text, i18n, theme
from .ui import paint
from .ui.anim import Anim
from .ui.icons import draw_icon, set_window_icon
from .ui.scene import SceneState, draw_scene
from .ui.widgets import fit_text, rain_start_note, text_width
from .utils import fmt_temp, short_place, temp_unit_label


class MiniWindow(tk.Toplevel):
    BASE_W, BASE_H = 360, 212
    ART_X, ART_Y, ART_W, ART_H = 212, 50, 134, 116
    STRIP_Y0, STRIP_Y1 = 176, 202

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
        # The card grows with the Text size setting so lines never overlap.
        self.s = max(0.8, theme.font_scale())
        self.W = int(round(self.BASE_W * self.s))
        self.H = int(round(self.BASE_H * self.s))
        self._art_box = tuple(int(round(v * self.s)) for v in
                              (self.ART_X, self.ART_Y, self.ART_W, self.ART_H))
        self._pill_box = (0, 0, 0, 0)
        self._strip_box = (0, 0, 0, 0)
        self._close_box = (0, 0, 0, 0)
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
        self._down = None
        self._moved = False
        self._menu = None
        self.scene_state = SceneState()
        self._anim = Anim(self)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._open_main)
        self.canvas.bind("<Button-3>", self._popup_menu)
        self._draw()
        self._anim.repeat(50, self._tick_art)

    # ------------------------------------------------------------------ data
    @staticmethod
    def _kind(cur):
        code = cur.get("code")
        return theme.condition_kind(code) if code is not None else "cloud"

    @staticmethod
    def _has_weather(cur):
        return bool(cur) and (cur.get("temp") is not None or cur.get("code") is not None)

    @staticmethod
    def _light_card():
        """The art sits on the card, so follow the card colour for contrast."""
        return theme.luminance(theme.CARD) > 0.55

    @staticmethod
    def _readable(color, bg):
        """Darken a status colour until it reads well on a light tint."""
        for amount in (0.0, 0.2, 0.35, 0.5, 0.65):
            candidate = theme.mix(color, "#000000", amount)
            if theme.contrast(candidate, bg) >= 4.5:
                return candidate
        return "#0B0F14"

    def _current(self):
        return (self.app.weather or {}).get("current") or {}

    # ------------------------------------------------------------------ draw
    def refresh(self) -> None:
        self._draw()

    def _tick_art(self, dt) -> None:
        try:
            if not self.winfo_exists() or not self.winfo_ismapped():
                return
        except tk.TclError:
            return
        cur = self._current()
        if not self._has_weather(cur):
            return
        ax, ay, aw, ah = self._art_box
        draw_scene(self.canvas, ax, ay, aw, ah, self._kind(cur), cur.get("is_day", True),
                   self.scene_state, dt, tags="mini_art", moon_bg=theme.CARD,
                   light=self._light_card())

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        s, w, h = self.s, self.W, self.H
        weather = self.app.weather or {}
        cur = weather.get("current") or {}
        daily = weather.get("daily") or {}
        place = self.app.settings.place or {}
        unit = self.app.settings.temp_unit()
        alerts = list(self.app.alerts or [])
        top = alerts[0] if alerts else None
        color = (theme.SEVERITY_COLOR.get(top.severity, theme.WARN)
                 if top is not None else theme.OK)

        # Card background with a severity stripe on the left edge.
        paint.round_rect(c, 0, 0, w - 1, h - 1, 18 * s, fill=theme.BORDER, outline="")
        paint.round_rect(c, 1, 1, w - 2, h - 2, 17 * s, fill=theme.CARD, outline="")
        paint.round_rect(c, 1, 1, 6 * s, h - 2, 3 * s, fill=color, outline="")

        # Alert pill on the right. Its width follows the text in each language.
        pill_text = i18n.count_text(len(alerts)) if alerts else i18n.t("alerts.all_clear")
        f_pill = theme.font(8, "bold")
        pill_label = fit_text(pill_text, f_pill, 140 * s - 37 * s)
        pill_w = max(70 * s, text_width(pill_label, f_pill) + 37 * s)
        pill_x1 = w - 48 * s
        pill_x0 = pill_x1 - pill_w
        pill_y0, pill_y1 = 10 * s, 34 * s
        self._pill_box = (pill_x0, pill_y0, pill_x1, pill_y1)
        left_w = pill_x0 - 20 * s - 12 * s

        # Header: place, last check and paused state.
        f_place = theme.font(11, "bold")
        name = short_place(place) if place.get("name") else i18n.t("mini.no_location")
        c.create_text(20 * s, 13 * s, text=fit_text(name, f_place, left_w), anchor="nw",
                      font=f_place, fill=theme.TEXT)
        checked = self.app._checked_text() if hasattr(self.app, "_checked_text") else ""
        if checked:
            f_checked = theme.font(8)
            c.create_text(20 * s, 33 * s,
                          text=fit_text(i18n.t("mini.checked", time=checked), f_checked,
                                        pill_x0 - 28 * s),
                          anchor="nw", font=f_checked, fill=theme.MUTED)
        if self.app.status == "paused":
            c.create_text(pill_x1, 36 * s, text=i18n.t("mini.paused"), anchor="ne",
                          font=theme.font(7, "bold"), fill=theme.WARN)
        draw_icon(c, "close", w - 24 * s, 21 * s, 10 * s, theme.MUTED, 1.4 * s)
        self._close_box = (w - 42 * s, 0, w, 40 * s)

        pill_fill = theme.mix(color, theme.CARD, 0.82)
        pill_fg = self._readable(color, pill_fill)
        cy_pill = (pill_y0 + pill_y1) / 2
        paint.round_rect(c, pill_x0, pill_y0, pill_x1, pill_y1, 12 * s,
                         fill=pill_fill, outline="")
        start = pill_x0 + 10 * s
        draw_icon(c, "bell" if alerts else "shield", start + 6 * s, cy_pill, 12 * s,
                  pill_fg, 1.6 * s)
        c.create_text(start + 17 * s, cy_pill, text=pill_label, anchor="w",
                      font=f_pill, fill=pill_fg)

        # Temperature, condition, high/low and the rain start note.
        f_temp = theme.font(32, "bold")
        temp_text = fmt_temp(cur.get("temp"), unit)
        c.create_text(20 * s, 48 * s, text=temp_text, anchor="nw", font=f_temp, fill=theme.TEXT)
        if cur.get("temp") is not None:
            line_h = tkfont.Font(font=f_temp).metrics("linespace")
            c.create_text(24 * s + text_width(temp_text, f_temp), 48 * s + line_h - 2 * s,
                          text=temp_unit_label(unit), anchor="sw",
                          font=theme.font(11, "bold"), fill=theme.MUTED)
        text_w = (self.ART_X - 20 - 8) * s
        f_cond = theme.font(10, "bold")
        condition = (theme.condition_label(cur.get("code"))
                     if self._has_weather(cur) else i18n.t("mini.waiting"))
        c.create_text(20 * s, 97 * s, text=fit_text(condition, f_cond, text_w), anchor="nw",
                      font=f_cond, fill=theme.TEXT_SOFT)

        hi = (daily.get("tmax") or [None])[0]
        lo = (daily.get("tmin") or [None])[0]
        parts = []
        if hi is not None:
            parts.append(f"H {fmt_temp(hi, unit)}°")
        if lo is not None:
            parts.append(f"L {fmt_temp(lo, unit)}°")
        if parts:
            f_hi = theme.font(9)
            c.create_text(20 * s, 120 * s,
                          text=fit_text("   ·   ".join(parts), f_hi, text_w),
                          anchor="nw", font=f_hi, fill=theme.MUTED)

        rain_text, raining = rain_start_note(weather)
        if rain_text:
            f_rain = theme.font(9, "bold")
            c.create_text(20 * s, 143 * s, text=fit_text(rain_text, f_rain, text_w),
                          anchor="nw", font=f_rain,
                          fill=theme.ACCENT if raining else theme.MUTED)

        # Animated weather art, drawn directly on the card background.
        ax, ay, aw, ah = self._art_box
        if self._has_weather(cur):
            draw_scene(c, ax, ay, aw, ah, self._kind(cur), cur.get("is_day", True),
                       self.scene_state, 0.04, tags="mini_art", moon_bg=theme.CARD,
                       light=self._light_card())
        else:
            c.create_text(ax + aw / 2, ay + ah / 2, text="--",
                          font=theme.font(18, "bold"), fill=theme.MUTED)

        # Bottom strip: the top alert, or the all-clear note.
        sx0, sy0, sx1, sy1 = 14 * s, self.STRIP_Y0 * s, w - 14 * s, self.STRIP_Y1 * s
        self._strip_box = (sx0, sy0, sx1, sy1)
        cy_strip = (sy0 + sy1) / 2
        strip_fill = theme.mix(color, theme.CARD, 0.84)
        strip_fg = self._readable(color, strip_fill)
        paint.round_rect(c, sx0, sy0, sx1, sy1, 9 * s, fill=strip_fill, outline="")
        draw_icon(c, "bell" if top is not None else "shield", sx0 + 16 * s, cy_strip,
                  12 * s, strip_fg, 1.6 * s)
        strip_text = ((alert_text.localize(top.title) or i18n.count_text(len(alerts)))
                      if top is not None else i18n.t("places.no_alert"))
        f_strip = theme.font(9, "bold")
        c.create_text(sx0 + 28 * s, cy_strip,
                      text=fit_text(strip_text, f_strip, sx1 - sx0 - 42 * s),
                      anchor="w", font=f_strip, fill=strip_fg)

    # ------------------------------------------------------------------ actions
    def _open_main(self, _event=None) -> None:
        self.app.show_main()

    def _open_alerts(self) -> None:
        self.app.show_main()
        self.app.go_to("alerts")

    def _popup_menu(self, event) -> None:
        menu = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT,
                       activebackground=theme.ACCENT, activeforeground=theme.ON_ACCENT)
        menu.add_command(label=i18n.t("tray.open"), command=self.app.show_main)
        menu.add_command(label=i18n.t("tray.refresh"),
                         command=lambda: self.app.request_refresh(manual=True))
        menu.add_command(label=i18n.t("nav.alerts"), command=self._open_alerts)
        menu.add_separator()
        menu.add_command(label=i18n.t("common.close"), command=self.close)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        self._menu = menu

    def _in_alerts_area(self, x, y) -> bool:
        px0, py0, px1, py1 = self._pill_box
        if px0 <= x <= px1 and py0 <= y <= py1:
            return True
        sx0, sy0, sx1, sy1 = self._strip_box
        return sx0 <= x <= sx1 and sy0 <= y <= sy1

    # ------------------------------------------------------------------ events
    def _press(self, event) -> None:
        self._drag = None
        self._moved = False
        self._down = (event.x, event.y)
        x0, y0, x1, y1 = self._close_box
        if x0 <= event.x <= x1 and y0 <= event.y <= y1:
            self.close()
            return
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _move(self, event) -> None:
        if not self._drag:
            return
        if not self._moved:
            dx = abs(event.x - self._down[0])
            dy = abs(event.y - self._down[1])
            if dx < 4 and dy < 4:
                return
            self._moved = True
        dx, dy = self._drag
        self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _release(self, _event=None) -> None:
        if self._drag is not None and not self._moved and self._down:
            if self._in_alerts_area(*self._down):
                self._open_alerts()
        if self._drag is not None and self._moved:
            self._save_position(True)
        self._drag = None
        self._moved = False

    def _save_position(self, on) -> None:
        self.app.settings.set("mini", {"on": on, "x": self.winfo_x(), "y": self.winfo_y()})
        self.app.settings.save()

    def close(self) -> None:
        """The user closed the card: remember that it must stay closed."""
        self._save_position(False)
        self.hide()

    def hide(self) -> None:
        """Remove the card for this session without changing the saved choice."""
        self.app.mini = None
        try:
            self.destroy()
        except tk.TclError:
            pass
