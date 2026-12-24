"""Radar page: animated RainViewer radar over NASA base tiles."""
from __future__ import annotations

import math
import threading
import time
import tkinter as tk
from datetime import datetime

from PIL import ImageTk

from .. import api, i18n, radar, theme
from ..utils import clamp, compass_long, fmt_temp, human_time_ago, mix, short_place
from . import paint
from .icons import draw_icon
from .scene import Spinner
from .widgets import Chip, IconButton, PillButton, label


class Timeline(tk.Canvas):
    def __init__(self, master, height=26, bg=theme.CARD):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.count = 0
        self.index = 0
        self.bg = bg
        self.on_seek = None
        self.bind("<Button-1>", self._click)
        self.bind("<Configure>", lambda e: self._draw())
        self.configure(cursor="hand2")

    def set(self, count, index):
        self.count = count
        self.index = index
        self._draw()

    def _click(self, event):
        if not self.count or not self.on_seek:
            return
        w = self.winfo_width()
        pad = 10
        frac = clamp((event.x - pad) / max(1, w - 2 * pad), 0, 1)
        self.on_seek(int(round(frac * (self.count - 1))))

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 40 or not self.count:
            return
        pad = 10
        step = (w - 2 * pad) / max(1, self.count - 1)
        if self.count > 1:
            self.create_line(pad, 13, pad + (self.count - 1) * step, 13, fill="#1B2740", width=2)
        for i in range(self.count):
            x = pad + i * step
            active = i == self.index
            paint.round_rect(self, x - 2, 8 if active else 10, x + 2, 18 if active else 16, 2,
                             fill=theme.ACCENT if active else "#26344D", outline="")


class RadarPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.zoom = int(app.settings.get("radar.zoom", 6) or 6)
        self.colorblind = bool(app.settings.get("radar.colorblind", False))
        self.center = self._place_center()
        self.frames = []
        self.index = 0
        self.cache = {}
        self.pending = set()
        self.gen = 0
        self.cache_key = None
        self.playing = not theme.reduce_motion()
        self.shown = False
        self.photo = None
        self.image_item = None
        self.index_time = 0
        self.host = ""
        self.base = None
        self.base_pending = False
        self.loading_index = False
        self.last_show = time.time()
        self._drag = None
        self._render_job = None
        self._anim_job = None
        self._size = (0, 0)

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("radar.title"), 16, "bold", theme.TEXT).pack(side="left")
        self.place_chip = Chip(head, "—", theme.ACCENT, bg=theme.BG)
        self.place_chip.pack(side="left", padx=10)
        self.how = tk.Label(head, text=i18n.t("radar.how"),
                            font=theme.font(8), fg=theme.MUTED, bg=theme.BG)
        self.how.pack(side="left", padx=(4, 0))
        self.now_btn = PillButton(head, i18n.t("radar.my_location"), command=self.recenter, variant="ghost",
                                  icon="location", height=32, font=theme.font(8, "bold"))
        self.now_btn.pack(side="right")

        card = tk.Frame(self, bg=theme.CARD)
        card.grid(row=1, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(0, weight=1)
        self.map = tk.Canvas(card, bg="#080D1A", highlightthickness=0, bd=0)
        self.map.grid(row=0, column=0, sticky="nsew")
        self.map.bind("<Configure>", self._on_map_resize)
        self.map.bind("<ButtonPress-1>", self._drag_start)
        self.map.bind("<B1-Motion>", self._drag_move)
        self.map.bind("<ButtonRelease-1>", self._drag_end)
        self.map.bind("<MouseWheel>", self._on_wheel)

        # floating controls
        self.play_btn = IconButton(self.map, "pause" if self.playing else "play",
                                   self.toggle_play, size=38, bg="#0D1728", color=theme.TEXT)
        self.play_win = self.map.create_window(18, 18, window=self.play_btn, anchor="nw")
        self.zoom_in = IconButton(self.map, "plus", lambda: self.zoom_by(1), size=34, bg="#0D1728",
                                  color=theme.TEXT_SOFT)
        self.map.create_window(64, 20, window=self.zoom_in, anchor="nw")
        self.zoom_out = IconButton(self.map, "minus", lambda: self.zoom_by(-1), size=34, bg="#0D1728",
                                   color=theme.TEXT_SOFT)
        self.map.create_window(100, 20, window=self.zoom_out, anchor="nw")
        self.spinner = Spinner(self.map, size=24, bg="#0D1728")
        self.map.create_window(142, 24, window=self.spinner, anchor="nw")

        foot = tk.Frame(self, bg=theme.BG)
        foot.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.timeline = Timeline(foot, height=26, bg=theme.BG)
        self.timeline.pack(fill="x")
        self.timeline.on_seek = self.seek
        self.caption = label(foot, i18n.t("radar.waiting"), 8, fg=theme.MUTED)
        self.caption.pack(anchor="w", pady=(2, 0))
        self.map.after(400, self.load_index)

    # ------------------------------------------------------------------ data
    def _place_center(self):
        place = self.app.settings.place
        if place.get("lat") is None:
            return (40.0, 10.0)
        return (float(place["lat"]), float(place["lon"]))

    def _place_center_int(self):
        return (round(self.center[0], 3), round(self.center[1], 3))

    def _map_size(self):
        w = max(320, self.map.winfo_width())
        h = max(240, self.map.winfo_height())
        return w, h

    def load_index(self):
        if self.loading_index:
            return
        self.loading_index = True
        self.spinner.start()
        threading.Thread(target=self._index_worker, daemon=True).start()

    def _index_worker(self):
        try:
            data = api.fetch_radar_index()
        except Exception:
            data = {"host": "", "frames": []}
        self.app.queue.put(("radar", 0, data))

    def on_radar_index(self, data):
        self.loading_index = False
        self.spinner.stop()
        frames = (data or {}).get("frames") or []
        if not frames:
            self.caption.config(text=i18n.t("radar.unreachable"))
            return
        self.frames = frames
        self.host = data.get("host")
        self.index_time = time.time()
        self.cache.clear()
        self.pending.clear()
        self.index = max(0, len(frames) - (1 + sum(1 for f in frames if f.get("forecast"))))
        first_now = next((i for i, f in enumerate(frames) if not f.get("forecast")), 0)
        self.index = max(self.index, first_now)
        self.place_chip.set(short_place(self.app.settings.place), theme.ACCENT)
        self.timeline.set(len(frames), self.index)
        self._ensure(self.index)
        self._ensure(min(len(frames) - 1, self.index + 1))
        self._update_caption()
        self._schedule_play()

    def _ensure(self, idx):
        if not self.frames or not self.host:
            return
        if self.base is None and not self.base_pending:
            self.base_pending = True
            w, h = self._map_size()
            threading.Thread(target=self._base_worker,
                             args=(self.gen, w, h, self.zoom, self.center), daemon=True).start()
        if idx in self.cache or idx in self.pending:
            return
        w, h = self._map_size()
        frame = self.frames[idx]
        gen = self.gen
        key = (self.zoom, *self._place_center_int(), w, h, self.colorblind)
        self.cache_key = key
        self.pending.add(idx)
        threading.Thread(target=self._render_worker,
                         args=(gen, idx, (self.host, frame["path"]), w, h, self.zoom, self.center),
                         daemon=True).start()

    def _base_worker(self, gen, w, h, zoom, center):
        try:
            img = radar.render(center[0], center[1], w, h, zoom, radar=None,
                               colorblind=self.colorblind)
        except Exception:
            img = None
        self.app.queue.put(("radar_base", 0, (gen, img)))

    def on_radar_base(self, gen, img):
        self.base_pending = False
        if gen != self.gen or img is None:
            return
        self.base = img
        if self.image_item is None:
            self.photo = ImageTk.PhotoImage(img)
            self.image_item = self.map.create_image(0, 0, anchor="nw", image=self.photo)
            self.map.tag_lower(self.image_item)
            self._draw_hud(self.index)

    def _render_worker(self, gen, idx, frame, w, h, zoom, center):
        try:
            img = radar.render(center[0], center[1], w, h, zoom, radar=frame,
                               colorblind=self.colorblind)
        except Exception:
            img = None
        self.app.queue.put(("radar_frame", 0, (gen, idx, img)))

    def on_radar_frame(self, gen, idx, img):
        self.pending.discard(idx)
        if gen != self.gen:
            return
        if img is None:
            return
        self.cache[idx] = img
        if len(self.cache) > 14:
            for key in list(self.cache.keys())[:-14]:
                self.cache.pop(key, None)
        if idx == self.index or not self.shown:
            self.index = idx
            self.timeline.set(len(self.frames), idx)
            self._show(idx)
            self._ensure((idx + 1) % max(1, len(self.frames)))
            self._schedule_play()
        if not self.pending:
            self.spinner.stop()

    def _show(self, idx):
        img = self.cache.get(idx)
        if img is None:
            return
        self.photo = ImageTk.PhotoImage(img)
        if self.image_item is None:
            self.image_item = self.map.create_image(0, 0, anchor="nw", image=self.photo)
        else:
            self.map.itemconfigure(self.image_item, image=self.photo)
            self.map.coords(self.image_item, 0, 0)
        self.map.tag_lower(self.image_item)
        self.last_show = time.time()
        self.shown = True
        self.spinner.stop()
        self._draw_hud(idx)
        self._update_caption()

    def _draw_hud(self, idx):
        c = self.map
        c.delete("hud")
        w, h = self._map_size()
        frame = self.frames[idx] if idx < len(self.frames) else None
        stamp = ""
        forecast = False
        if frame:
            dt = datetime.fromtimestamp(frame["time"])
            stamp = dt.strftime("%H:%M")
            forecast = bool(frame.get("forecast"))

        # top-right timestamp
        if stamp:
            paint.round_rect(c, w - 168, 18, w - 18, 50, 10, fill="#0B1424", outline="#1E2C44",
                             tags="hud")
            c.create_text(w - 153, 34, text=stamp, anchor="w", font=theme.font(10, "bold"),
                          fill=theme.TEXT, tags="hud")
            tag = i18n.t("radar.hud_forecast") if forecast else i18n.t("radar.hud_observed")
            c.create_text(w - 104, 34, text=tag, anchor="w", font=theme.font(7), fill=theme.MUTED,
                          tags="hud")

        # legend bottom-left
        lx, ly = 18, h - 54
        paint.round_rect(c, lx - 6, ly - 12, lx + 220, ly + 34, 10, fill="#0B1424",
                         outline="#1E2C44", tags="hud")
        c.create_text(lx, ly - 2, text=i18n.t("radar.rain_intensity"), anchor="w", font=theme.font(7, "bold"),
                      fill=theme.MUTED, tags="hud")
        sw = 24
        for i, (color, _) in enumerate(radar.legend_colors(self.colorblind)):
            c.create_rectangle(lx + i * sw, ly + 8, lx + i * sw + sw - 1, ly + 18, fill=color,
                               outline="", tags="hud")
        c.create_text(lx, ly + 26, text=i18n.t("radar.light"), anchor="w", font=theme.font(6),
                      fill=theme.MUTED_DIM, tags="hud")
        c.create_text(lx + 8 * sw - 2, ly + 26, text=i18n.t("radar.heavy"), anchor="e", font=theme.font(6),
                      fill=theme.MUTED_DIM, tags="hud")

        # scale bar bottom-right
        px, text = radar.scale_bar(w, self.zoom, self.center[0])
        bx = w - 26 - px
        by = h - 30
        paint.round_rect(c, bx - 14, by - 24, w - 12, by + 16, 8, fill="#0B1424", outline="#1E2C44",
                         tags="hud")
        c.create_line(bx, by, bx + px, by, fill=theme.TEXT_SOFT, width=2, tags="hud")
        c.create_line(bx, by - 4, bx, by + 4, fill=theme.TEXT_SOFT, width=2, tags="hud")
        c.create_line(bx + px, by - 4, bx + px, by + 4, fill=theme.TEXT_SOFT, width=2, tags="hud")
        c.create_text(bx + px / 2, by - 12, text=text, font=theme.font(7, "bold"),
                      fill=theme.TEXT_SOFT, tags="hud")

        # centre marker pulse (drawn above image)
        cx, cy = w / 2, h / 2
        c.create_oval(cx - 13, cy - 13, cx + 13, cy + 13, outline="#FFFFFF", width=1,
                      dash=(2, 3), tags="hud")
        c.create_text(w - 20, 64, text=f"{self.center[0]:.2f}, {self.center[1]:.2f}", anchor="e",
                      font=theme.font(7), fill=theme.MUTED_DIM, tags="hud")

        if not self.frames and not self.loading_index:
            c.create_text(w / 2, h / 2 + 40, text=i18n.t("radar.no_data"),
                          font=theme.font(10), fill=theme.TEXT_SOFT, tags="hud")
        self._draw_warnings(w, h)

    def _draw_warnings(self, w, h):
        """Draw the official warning areas over the radar image."""
        c = self.map
        c.delete("warn")
        key = self.app.settings.place_key(self.app.settings.place)
        data = (self.app.place_data or {}).get(key, {}) or {}
        warnings = data.get("nws") or []
        cx, cy = radar.lonlat_to_world(self.center[0], self.center[1], self.zoom)
        drawn = 0
        for raw in warnings:
            geom = raw.get("geometry") or {}
            kind = geom.get("type")
            coords = geom.get("coordinates") or []
            if kind == "Polygon":
                rings = [coords[0]] if coords else []
            elif kind == "MultiPolygon":
                rings = [poly[0] for poly in coords if poly]
            else:
                continue
            sev = str(raw.get("severity") or "").lower()
            color = theme.SEVERITY_COLOR.get(sev, theme.WARN)
            for ring in rings:
                pts = []
                visible = False
                for pair in ring or []:
                    try:
                        lon, lat = float(pair[0]), float(pair[1])
                    except (IndexError, TypeError, ValueError):
                        continue
                    x, y = radar.lonlat_to_world(lat, lon, self.zoom)
                    sx, sy = x - cx + w / 2, y - cy + h / 2
                    pts.extend((sx, sy))
                    if -60 <= sx <= w + 60 and -60 <= sy <= h + 60:
                        visible = True
                if visible and len(pts) >= 6:
                    item = c.create_polygon(
                        pts, fill=color, stipple="gray12", outline=color, width=1.6,
                        tags=("warn",))
                    c.tag_bind(item, "<Button-1>",
                               lambda e: self.app.go_to("alerts"))
                    drawn += 1
        for event in data.get("gdacs") or []:
            try:
                lat, lon = float(event["lat"]), float(event["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            x, y = radar.lonlat_to_world(lat, lon, self.zoom)
            sx, sy = x - cx + w / 2, y - cy + h / 2
            if not (-80 <= sx <= w + 80 and -80 <= sy <= h + 80):
                continue
            mpp = 156543.03392 * max(0.15, math.cos(math.radians(lat))) / (2 ** self.zoom)
            radius = max(10.0, min(260.0, 150000 / max(1, mpp)))
            level = str(event.get("alertlevel") or "Green").lower()
            color = (theme.EXTREME if level == "red" else theme.WARN
                     if level == "orange" else theme.OK)
            item = c.create_oval(sx - radius, sy - radius, sx + radius, sy + radius,
                                 outline=color, width=1.6, dash=(4, 3), tags=("warn",))
            c.tag_bind(item, "<Button-1>", lambda e: self.app.go_to("alerts"))
            drawn += 1
        if drawn:
            paint.round_rect(c, 182, 18, 320, 48, 10, fill="#0B1424", outline="#1E2C44",
                             tags="warn")
            text = (i18n.t("radar.warning_one") if drawn == 1
                    else i18n.t("radar.warnings", count=drawn))
            c.create_text(192, 33, text=text, anchor="w",
                          font=theme.font(8, "bold"), fill=theme.EXTREME, tags="warn")

    # ------------------------------------------------------------------ controls
    def toggle_play(self):
        self.playing = not self.playing
        self.play_btn.set_icon("pause" if self.playing else "play")
        if self.playing:
            self._schedule_play()

    def _schedule_play(self, delay=700):
        if theme.reduce_motion() and not self.playing:
            return
        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
        self._anim_job = self.after(delay, self._advance)

    def _advance(self):
        self._anim_job = None
        if not self.playing or not self.frames:
            return
        if not self.shown:
            # wait for the first radar frame instead of running past it
            self._schedule_play(350)
            return
        nxt = (self.index + 1) % len(self.frames)
        self.index = nxt
        self.timeline.set(len(self.frames), nxt)
        if nxt in self.cache:
            self._show(nxt)
            self._ensure((nxt + 1) % max(1, len(self.frames)))
            self._schedule_play()
        else:
            self.spinner.start()
            if not self.shown and self.image_item is None:
                self.caption.config(text=i18n.t("radar.loading"))
            self._ensure(nxt)

    def seek(self, idx):
        if not self.frames:
            return
        self.playing = False
        self.play_btn.set_icon("play")
        self.index = int(clamp(idx, 0, len(self.frames) - 1))
        self.timeline.set(len(self.frames), self.index)
        self._ensure(self.index)
        if self.index in self.cache:
            self._show(self.index)

    def zoom_by(self, delta):
        self.set_zoom(self.zoom + delta)

    def set_zoom(self, zoom):
        zoom = int(clamp(zoom, 2, radar.max_zoom()))
        if zoom == self.zoom:
            return
        self.zoom = zoom
        self.app.settings.set("radar.zoom", zoom)
        self.app.settings.save()
        self.gen += 1
        self.cache.clear()
        self.pending.clear()
        self.base = None
        self.base_pending = False
        self.shown = False
        self.image_item = None
        self.map.delete("all")
        self._rebuild_widgets()
        self._ensure(self.index)
        self._update_caption()
        if self.playing:
            self._schedule_play(400)

    def recenter(self):
        place = self.app.settings.place
        if place.get("lat") is None:
            return
        self.center = (float(place["lat"]), float(place["lon"]))
        self._reload_view()

    def on_place_changed(self):
        self.center = self._place_center()
        self.frames = []
        self.index_time = 0
        self._reload_view()
        self.load_index()

    def _reload_view(self):
        self.gen += 1
        self.cache.clear()
        self.pending.clear()
        self.base = None
        self.base_pending = False
        self.shown = False
        self.image_item = None
        self.map.delete("all")
        self._rebuild_widgets()
        self.place_chip.set(short_place(self.app.settings.place), theme.ACCENT)
        if self.frames:
            self._ensure(self.index)
        self._draw_hud(self.index)

    def _rebuild_widgets(self):
        self.map.create_window(18, 18, window=self.play_btn, anchor="nw")
        self.map.create_window(64, 20, window=self.zoom_in, anchor="nw")
        self.map.create_window(100, 20, window=self.zoom_out, anchor="nw")
        self.map.create_window(142, 24, window=self.spinner, anchor="nw")

    def _update_caption(self):
        if not self.frames:
            return
        observed = sum(1 for f in self.frames if not f.get("forecast"))
        total = len(self.frames)
        updated = human_time_ago(time.time() - self.index_time) if self.index_time else "—"
        self.caption.config(
            text=i18n.t("radar.caption", total=total, observed=observed,
                        forecast=total - observed, zoom=self.zoom, updated=updated)
        )

    # ------------------------------------------------------------------ events
    def _on_map_resize(self, event):
        if (event.width, event.height) == self._size:
            return
        self._size = (event.width, event.height)
        if self._render_job:
            try:
                self.after_cancel(self._render_job)
            except Exception:
                pass
        self._render_job = self.after(350, self._resize_render)

    def _resize_render(self):
        self.gen += 1
        self.cache.clear()
        self.pending.clear()
        self.base = None
        self.base_pending = False
        self.shown = False
        self.image_item = None
        self.map.delete("all")
        self._rebuild_widgets()
        if self.frames:
            self._ensure(self.index)
        self._draw_hud(self.index)

    def _drag_start(self, event):
        self._drag = (event.x, event.y, event.x, event.y, self.center)
        self.playing = False
        self.play_btn.set_icon("play")

    def _drag_move(self, event):
        if not self._drag:
            return
        x0, y0, _x, _y, _center = self._drag
        dx, dy = event.x - x0, event.y - y0
        if self.image_item is not None:
            self.map.coords(self.image_item, dx, dy)
        self._drag = (x0, y0, event.x, event.y, _center)

    def _drag_end(self, event):
        if not self._drag:
            return
        x0, y0, _x, _y, center = self._drag
        dx, dy = event.x - x0, event.y - y0
        self._drag = None
        if abs(dx) < 3 and abs(dy) < 3:
            return
        w, h = self._map_size()
        cx, cy = radar.lonlat_to_world(center[0], center[1], self.zoom)
        lat, lon = radar.world_to_lonlat(cx - dx, cy - dy, self.zoom)
        self.center = (clamp(lat, -80, 80), ((lon + 180) % 360) - 180)
        self._reload_view()

    def _on_wheel(self, event):
        self.set_zoom(self.zoom + (1 if event.delta > 0 else -1))

    # ------------------------------------------------------------------ app hooks
    def on_show(self):
        self.place_chip.set(short_place(self.app.settings.place), theme.ACCENT)
        if not self.frames and not self.loading_index:
            self.load_index()
        if time.time() - self.index_time > 600 and self.index_time:
            self.load_index()
        if self.playing and not self._anim_job:
            self._schedule_play()

    def on_hide(self):
        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

    def refresh_data(self):
        self.place_chip.set(short_place(self.app.settings.place), theme.ACCENT)
        colorblind = bool(self.app.settings.get("radar.colorblind", False))
        if colorblind != self.colorblind:
            self.colorblind = colorblind
            self._reload_view()
        self._update_caption()
        w, h = self._map_size()
        self._draw_warnings(w, h)
