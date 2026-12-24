"""Map pin place picker dialog built on the radar base-map renderer."""
from __future__ import annotations

import threading
import tkinter as tk

from PIL import ImageTk

from .. import api, i18n, radar, theme
from .widgets import PillButton, label


class MapPickerDialog(tk.Toplevel):
    """Pick a place by clicking a point on the map."""

    def __init__(self, parent, app, initial_place: dict | None = None, on_pick=None):
        host = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
        super().__init__(host)
        self.app = app
        self.on_pick = on_pick
        self.title(i18n.t("settings.map_pick"))
        self.configure(bg=theme.BG)
        self.transient(host)
        self.geometry("780x620")
        self.minsize(560, 460)
        place = initial_place or {}
        if place.get("lat") is not None and place.get("lon") is not None:
            self.center_lat = float(place["lat"])
            self.center_lon = float(place["lon"])
            self.pin_lat = float(place["lat"])
            self.pin_lon = float(place["lon"])
            self.zoom = 8
        else:
            self.center_lat, self.center_lon = 40.0, -98.0
            self.pin_lat = self.pin_lon = None
            self.zoom = 4
        self._photo = None
        self._render_token = 0
        self._render_job = None
        self._drag = None
        self._dragged = False
        self._busy = False
        self._closed = False
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.after(80, self._request_render)
        try:
            self.grab_set()
        except Exception:
            pass

    def _build(self):
        top = tk.Frame(self, bg=theme.BG)
        top.pack(fill="x", padx=16, pady=(12, 6))
        label(top, i18n.t("settings.map_pick"), 12, "bold", theme.TEXT, bg=theme.BG).pack(side="left")
        label(top, "Click to drop a pin · drag to move · wheel to zoom", 8,
              fg=theme.MUTED, bg=theme.BG).pack(side="left", padx=(12, 0))
        PillButton(top, "+", command=lambda: self._zoom(1), width=34, height=30,
                   variant="soft", font=theme.font(10, "bold")).pack(side="right", padx=(6, 0))
        PillButton(top, "−", command=lambda: self._zoom(-1), width=34, height=30,
                   variant="soft", font=theme.font(10, "bold")).pack(side="right")

        self.canvas = tk.Canvas(self, bg="#0A1220", highlightthickness=1,
                                highlightbackground=theme.BORDER, bd=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom(1))
        self.canvas.bind("<Button-5>", lambda e: self._zoom(-1))

        bottom = tk.Frame(self, bg=theme.BG)
        bottom.pack(fill="x", padx=16, pady=(0, 14))
        self.coords_label = label(bottom, "", 9, fg=theme.TEXT_SOFT, bg=theme.BG)
        self.coords_label.pack(side="left")
        PillButton(bottom, i18n.t("settings.map_pick"), command=self._use_point,
                   height=34, font=theme.font(9, "bold")).pack(side="right")
        PillButton(bottom, i18n.t("common.cancel"), command=self.close, height=34,
                   variant="ghost", font=theme.font(9, "bold")).pack(side="right", padx=(0, 8))
        self._update_coords()

    # ------------------------------------------------------------------ view
    def _size(self) -> tuple[int, int]:
        w = max(64, self.canvas.winfo_width())
        h = max(64, self.canvas.winfo_height())
        return w, h

    def _update_coords(self):
        if self.pin_lat is None or self.pin_lon is None:
            self.coords_label.config(text="No point selected")
        else:
            self.coords_label.config(text=f"{self.pin_lat:.4f}, {self.pin_lon:.4f}")

    def _draw_pin(self):
        self.canvas.delete("pin")
        if self.pin_lat is None or self.pin_lon is None:
            return
        w, h = self._size()
        try:
            x, y = radar.latlon_to_view_xy(self.center_lat, self.center_lon, self.zoom,
                                           w, h, self.pin_lat, self.pin_lon)
        except Exception:
            return
        if not (-20 <= x <= w + 20 and -20 <= y <= h + 20):
            return
        self.canvas.create_oval(x - 10, y - 10, x + 10, y + 10, outline=theme.ACCENT,
                                width=2, tags="pin")
        self.canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=theme.ACCENT,
                                outline="#FFFFFF", width=1, tags="pin")
        self.canvas.create_line(x, y + 8, x, y + 22, fill=theme.ACCENT, width=2, tags="pin")
        self.canvas.create_oval(x - 11, y + 20, x + 11, y + 31, fill=theme.ACCENT,
                                outline="#FFFFFF", width=1, tags="pin")

    def _schedule_render(self, delay=30):
        if self._closed:
            return
        try:
            if self._render_job:
                self.after_cancel(self._render_job)
        except Exception:
            pass
        self._render_job = self.after(delay, self._request_render)

    def _on_resize(self, _event=None):
        self._draw_pin()
        self._schedule_render(120)

    def _request_render(self):
        self._render_job = None
        if self._closed:
            return
        w, h = self._size()
        if w < 40 or h < 40:
            return
        self._render_token += 1
        token = self._render_token
        center = (self.center_lat, self.center_lon, w, h, self.zoom)

        def work():
            try:
                image = radar.render(center[0], center[1], center[2], center[3],
                                     center[4], radar=None, marker=False)
            except Exception:
                image = None
            self._ui(lambda: self._on_render(token, image))

        threading.Thread(target=work, daemon=True).start()

    def _ui(self, callback):
        post = getattr(self.app, "post_ui", None)
        if callable(post):
            post(callback)
            return
        try:
            self.after(0, callback)
        except Exception:
            pass

    def _on_render(self, token, image):
        if self._closed or token != self._render_token or image is None:
            return
        try:
            if not self.winfo_exists():
                return
            self._photo = ImageTk.PhotoImage(image)
            self.canvas.delete("map")
            self.canvas.create_image(0, 0, anchor="nw", image=self._photo, tags="map")
            self.canvas.tag_lower("map")
            self._draw_pin()
        except Exception:
            pass

    # ------------------------------------------------------------------ input
    def _zoom(self, delta):
        new_zoom = max(3, min(radar.max_zoom(), self.zoom + delta))
        if new_zoom == self.zoom:
            return
        self.zoom = new_zoom
        self.coords_label.config(text=self.coords_label.cget("text"))
        self._schedule_render(20)

    def _on_wheel(self, event):
        self._zoom(1 if event.delta > 0 else -1)
        return "break"

    def _on_press(self, event):
        self._drag = (event.x, event.y)
        self._dragged = False

    def _on_motion(self, event):
        if not self._drag:
            return
        x0, y0 = self._drag
        dx, dy = event.x - x0, event.y - y0
        if abs(dx) + abs(dy) < 2:
            return
        self._dragged = True
        w, h = self._size()
        lat, lon = radar.view_to_latlon(self.center_lat, self.center_lon, self.zoom,
                                        w, h, w / 2.0 - dx, h / 2.0 - dy)
        self.center_lat, self.center_lon = lat, lon
        self._drag = (event.x, event.y)
        self._draw_pin()
        self._schedule_render(120)

    def _on_release(self, event):
        was_drag = self._dragged
        self._drag = None
        self._dragged = False
        if was_drag:
            return
        w, h = self._size()
        lat, lon = radar.view_to_latlon(self.center_lat, self.center_lon, self.zoom,
                                        w, h, event.x, event.y)
        self.pin_lat, self.pin_lon = lat, lon
        self._update_coords()
        self._draw_pin()

    # ------------------------------------------------------------------ actions
    def _use_point(self):
        if self._busy or self.pin_lat is None or self.pin_lon is None:
            return
        self._busy = True
        lat, lon = float(self.pin_lat), float(self.pin_lon)

        def work():
            place = None
            try:
                place = api.reverse_label(lat, lon)
            except Exception:
                place = None
            if not isinstance(place, dict):
                place = {"name": f"{lat:.4f}, {lon:.4f}", "admin1": "", "country": "",
                         "country_code": "", "lat": lat, "lon": lon, "timezone": "auto",
                         "population": 0}
            self._ui(lambda: self._finish(place))

        threading.Thread(target=work, daemon=True).start()

    def _finish(self, place):
        self._busy = False
        if self._closed:
            return
        callback = self.on_pick
        self.close()
        if callable(callback):
            callback(place)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
