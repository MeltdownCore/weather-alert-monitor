"""Small animation helpers built on Tk's after() loop."""
from __future__ import annotations

import math
import time

from ..utils import ease_out_cubic, ease_out_back, clamp


class Anim:
    """A repeating or one-shot tween bound to a widget."""

    def __init__(self, widget):
        self.widget = widget
        self._jobs = []
        self.alive = True
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event=None):
        if event is not None and event.widget is not self.widget:
            return
        self.alive = False
        self.cancel()

    def cancel(self):
        for job in self._jobs:
            try:
                self.widget.after_cancel(job)
            except Exception:
                pass
        self._jobs = []

    def tween(self, duration_ms, on_frame, easing=ease_out_cubic, on_done=None, fps=60):
        """on_frame(t) with t from 0..1. Reduced motion jumps to the end."""
        self.cancel()
        from .. import theme
        if theme.reduce_motion():
            try:
                on_frame(1.0)
                if on_done:
                    on_done()
            except Exception:
                pass
            return
        start = time.perf_counter()
        interval = max(8, int(1000 / fps))

        def step():
            if not self.alive:
                return
            elapsed = (time.perf_counter() - start) * 1000.0
            raw = clamp(elapsed / max(1, duration_ms), 0.0, 1.0)
            try:
                on_frame(easing(raw))
            except Exception:
                return
            if raw >= 1.0:
                if on_done:
                    on_done()
                return
            self._jobs.append(self.widget.after(interval, step))

        step()

    def repeat(self, interval_ms, on_tick):
        """on_tick(dt_seconds). Stops when widget dies. Reduced motion runs once."""
        from .. import theme
        if theme.reduce_motion():
            try:
                on_tick(max(0.016, min(0.08, interval_ms / 1000.0)))
            except Exception:
                pass
            return
        last = [time.perf_counter()]

        def step():
            if not self.alive:
                return
            now = time.perf_counter()
            dt = now - last[0]
            last[0] = now
            try:
                on_tick(dt)
            except Exception:
                return
            self._jobs.append(self.widget.after(interval_ms, step))

        step()


def animate_number(widget, start, end, setter, duration=650, fmt="{:.0f}", easing=ease_out_cubic):
    anim = Anim(widget)

    def frame(t):
        value = start + (end - start) * t
        setter(fmt.format(value))

    anim.tween(duration, frame)
    return anim


def lerp_color(c1, c2, t):
    from ..utils import mix
    return mix(c1, c2, t)


class Pulse:
    def __init__(self, widget, on_tick, interval=40):
        self.anim = Anim(widget)
        self.t0 = None

    def start(self):
        pass


def phase() -> float:
    return time.perf_counter()
