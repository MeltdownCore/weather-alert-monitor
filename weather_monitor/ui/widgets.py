"""Reusable widgets: cards, buttons, toggles, chips, scrolling."""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from .. import theme
from ..utils import clamp, mix
from . import paint
from .anim import Anim
from .icons import draw_icon


def text_width(text: str, font) -> int:
    return tkfont.Font(font=font).measure(text)


def fit_text(text, font, max_w: float) -> str:
    """Normalise whitespace and trim with an ellipsis so text fits max_w pixels."""
    text = " ".join(str(text or "").split())
    if not text or max_w <= 0 or text_width(text, font) <= max_w:
        return text
    cut = text
    while cut and text_width(cut + "…", font) > max_w:
        cut = cut[:-1]
    return cut.rstrip() + "…"


def rain_start_note(weather) -> tuple[str, bool]:
    """Rain nowcast line for a weather payload, and whether rain is coming."""
    from .. import i18n
    minutely = (weather or {}).get("minutely") or {}
    precip = minutely.get("precip") or []
    if not precip:
        return "", False
    for index, value in enumerate(precip[:9]):
        if isinstance(value, (int, float)) and value >= 0.1:
            if index == 0:
                return i18n.t("dash.rain_now"), True
            return i18n.t("dash.rain_in", minutes=index * 15), True
    current = ((weather or {}).get("current") or {}).get("precip")
    if isinstance(current, (int, float)) and current >= 0.1:
        return i18n.t("dash.rain_now"), True
    return i18n.t("dash.no_rain"), False


class RoundCard(tk.Canvas):
    """Rounded card with a Frame body for normal widgets."""

    def __init__(self, master, radius=18, fill=None, border=None,
                 pad=16, gradient_to=None, hoverable=False, autosize=True, **kwargs):
        kwargs.setdefault("height", 1)
        super().__init__(master, bg=master["bg"], highlightthickness=0, bd=0, **kwargs)
        self.radius = radius
        self.fill = fill or theme.CARD
        self.border = border or theme.BORDER
        self.pad = pad
        self.gradient_to = gradient_to
        self.hoverable = hoverable
        self.autosize = autosize
        self._hover = False
        self.body = tk.Frame(self, bg=self.fill)
        self.body_id = self.create_window(0, 0, window=self.body, anchor="nw")
        self.bind("<Configure>", self._redraw)
        self.body.bind("<Configure>", self._auto_height)
        if hoverable:
            self.bind("<Enter>", self._on_enter)
            self.bind("<Leave>", self._on_leave)

    def refresh_height(self):
        """Re-measure after adding or removing widgets later."""
        self._auto_height()

    def _auto_height(self, _=None):
        if not self.autosize:
            return
        try:
            requested = self.body.winfo_reqheight() + 2 * self.pad + 2
            current = int(float(self.cget("height")))
        except (tk.TclError, ValueError):
            return
        if requested > 20 and abs(requested - current) > 4:
            self.configure(height=requested)

    def _on_enter(self, _=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, _=None):
        self._hover = False
        self._redraw()

    def _redraw(self, event=None):
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("card")
        border = theme.BORDER_HI if self._hover else self.border
        paint.round_rect(self, 0, 0, w - 1, h - 1, self.radius, fill=border, outline="", tags="card")
        inset = 1
        if self.gradient_to:
            steps = 26
            for i in range(steps):
                t = i / (steps - 1)
                y0 = inset + (h - 2 * inset) * t
                self.create_rectangle(inset + theme.radius(self.radius) * 0.4, y0,
                                      w - inset - theme.radius(self.radius) * 0.4,
                                      y0 + (h / steps) + 1.5,
                                      fill=mix(self.fill, self.gradient_to, t), outline="", tags="card")
            paint.round_rect(self, inset, inset, w - inset - 1, h - inset - 1, self.radius - 1,
                             fill="", outline=border, tags="card")
        else:
            paint.round_rect(self, inset, inset, w - inset - 1, h - inset - 1, self.radius - 1,
                             fill=self.fill, outline="", tags="card")
        self.tag_lower("card")
        self.itemconfigure(self.body_id, state="normal")
        self.coords(self.body_id, self.pad, self.pad)
        self.itemconfigure(self.body_id, width=max(1, w - 2 * self.pad),
                           height=max(1, h - 2 * self.pad))


class PillButton(tk.Canvas):
    """Rounded button with hover tween and optional leading icon."""

    def __init__(self, master, text="", command=None, width=None, height=38,
                 variant="primary", icon=None, font=None, radius=None, **kwargs):
        bg = kwargs.pop("bg", master["bg"])
        super().__init__(master, bg=bg, highlightthickness=1, highlightbackground=bg,
                         highlightcolor=theme.ACCENT, takefocus=1, bd=0,
                         height=height, width=width or 1, **kwargs)
        self.text = text
        self.command = command
        self.variant = variant
        self.icon = icon
        self.font = font or theme.font(10, "bold")
        self.radius = radius if radius is not None else height // 2
        self.height = height
        self._hover = 0.0
        self._pressed = False
        self._anim = Anim(self)
        self._measure()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<Button-1>", lambda e: self.focus_set(), add="+")
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", self._activate)
        self.bind("<space>", self._activate)
        self.bind("<Configure>", lambda e: self._draw())
        self.configure(cursor="hand2")

    def _colors(self):
        if self.variant == "primary":
            return theme.ACCENT, theme.ON_ACCENT, theme.ACCENT_DEEP, "#0B1020"
        if self.variant == "danger":
            return theme.EXTREME, "#FFFFFF", theme.darken(theme.EXTREME, 0.25), "#FFFFFF"
        if self.variant == "soft":
            return theme.CARD_HI, theme.TEXT, theme.BORDER_HI, theme.TEXT
        return theme.CARD, theme.TEXT_SOFT, theme.CARD_HI, theme.TEXT

    def _measure(self):
        width = text_width(self.text, self.font) + (30 if self.icon else 0) + 44
        try:
            current = int(float(self.cget("width")))
        except (TypeError, ValueError):
            current = 0
        if current <= 1:
            self.configure(width=width)
        self._draw()

    def set_text(self, text):
        self.text = text
        self._measure()

    def _draw(self):
        w = self.winfo_width()
        h = self.height
        if w <= 2:
            return
        self.delete("all")
        base, fg, hover, hover_fg = self._colors()
        fill = mix(base, hover, self._hover)
        color = mix(fg, hover_fg, self._hover)
        self.create_rectangle(0, 0, w, h, fill=self["bg"], outline="")
        paint.round_rect(self, 1, 1, w - 2, h - 2, self.radius, fill=fill, outline="")
        if self._hover > 0.02 and self.variant in ("ghost", "soft"):
            paint.round_rect(self, 1, 1, w - 2, h - 2, self.radius, fill="",
                             outline=theme.BORDER_HI)
        cx = w / 2
        if self.icon:
            total = text_width(self.text, self.font) + 26
            start = cx - total / 2
            draw_icon(self, self.icon, start + 8, h / 2, 15, color, 1.8)
            self.create_text(start + 24, h / 2, text=self.text, anchor="w",
                             font=self.font, fill=color)
        else:
            self.create_text(cx, h / 2 + 1, text=self.text, font=self.font, fill=color)

    def _activate(self, _=None):
        if self.command:
            self.command()
        return "break"

    def _on_enter(self, _=None):
        self._anim.tween(140, lambda t: (setattr(self, "_hover", t), self._draw()))

    def _on_leave(self, _=None):
        self._pressed = False
        self._anim.tween(180, lambda t: (setattr(self, "_hover", 1 - t), self._draw()))

    def _on_press(self, _=None):
        self._pressed = True
        self._anim.tween(90, lambda t: (setattr(self, "_hover", 1 - 0.25 * t), self._draw()))

    def _on_release(self, event=None):
        inside = 0 <= (event.x if event else 0) <= self.winfo_width() and 0 <= (event.y if event else 0) <= self.height
        if self._pressed and inside and self.command:
            self._anim.tween(150, lambda t: (setattr(self, "_hover", 0.75 + 0.25 * t), self._draw()))
            self.after(10, self.command)
        self._pressed = False


class IconButton(tk.Canvas):
    def __init__(self, master, icon="refresh", command=None, size=36, bg=None, color=None,
                 tooltip=""):
        bg = bg or master["bg"]
        super().__init__(master, bg=bg, width=size, height=size, highlightthickness=1,
                         highlightbackground=bg, highlightcolor=theme.ACCENT,
                         takefocus=1, bd=0)
        self.icon_name = icon
        self.command = command
        self.size = size
        self.color = color or theme.TEXT_SOFT
        self._hover = False
        self._anim = Anim(self)
        self.bind("<Enter>", lambda e: self._state(True))
        self.bind("<Leave>", lambda e: self._state(False))
        self.bind("<Button-1>", self._press)
        self.bind("<Return>", self._press)
        self.bind("<space>", self._press)
        self.configure(cursor="hand2")
        self._draw()

    def _press(self, _=None):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        if self.command:
            self.command()
        return "break"

    def set_icon(self, name):
        self.icon_name = name
        self._draw()

    def _state(self, inside):
        self._hover = inside
        self._anim.tween(140, lambda t: self._draw(1 if inside else 0) if False else self._draw())

    def _draw(self, *_):
        self.delete("all")
        if self._hover:
            paint.round_rect(self, 1, 1, self.size - 2, self.size - 2, self.size // 2,
                             fill=theme.CARD_HI, outline="")
        color = theme.TEXT if self._hover else self.color
        draw_icon(self, self.icon_name, self.size / 2, self.size / 2,
                  self.size * 0.46, color, 1.7)


class Toggle(tk.Canvas):
    def __init__(self, master, value=True, command=None, width=46, height=26, bg=None):
        bg = bg or master["bg"]
        super().__init__(master, bg=bg, width=width, height=height, highlightthickness=1,
                         highlightbackground=bg, highlightcolor=theme.ACCENT,
                         takefocus=1, bd=0)
        self.w, self.h = width, height
        self.value = bool(value)
        self.command = command
        self.progress = 1.0 if self.value else 0.0
        self._anim = Anim(self)
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._toggle)
        self.bind("<Return>", self._toggle)
        self.bind("<space>", self._toggle)
        self._draw()

    def _toggle(self, _=None):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self.value = not self.value
        target = 1.0 if self.value else 0.0
        start = self.progress
        self._anim.tween(180, lambda t: (setattr(self, "progress", start + (target - start) * t), self._draw()))
        if self.command:
            self.command(self.value)

    def set(self, value):
        self.value = bool(value)
        self.progress = 1.0 if self.value else 0.0
        self._draw()

    def _draw(self):
        self.delete("all")
        r = self.h / 2
        track = mix(theme.CARD_HI, theme.ACCENT, self.progress)
        paint.round_rect(self, 0, 0, self.w, self.h, r, fill=track, outline="")
        knob_x = r + (self.w - 2 * r) * self.progress
        self.create_oval(knob_x - r + 3, 3, knob_x + r - 3, self.h - 3,
                         fill="#FFFFFF", outline="")


class Segmented(tk.Canvas):
    def __init__(self, master, options, value=None, command=None, height=34,
                 bg=None, font=None, pad=3):
        bg = bg or master["bg"]
        self.options = [o[0] for o in options]
        self.labels = [o[1] for o in options]
        self.value = value or self.options[0]
        self.command = command
        self.height = height
        self.pad = pad
        self.font = font or theme.font(9, "bold")
        width = sum(max(44, text_width(lbl, self.font) + 26) for lbl in self.labels) + pad * 2
        super().__init__(master, bg=bg, height=height, width=width, highlightthickness=0, bd=0)
        self._anim = Anim(self)
        self.bind("<Button-1>", self._click)
        self.bind("<Right>", lambda e: self._step(1))
        self.bind("<Left>", lambda e: self._step(-1))
        self.bind("<Return>", self._click_key)
        self.bind("<space>", self._click_key)
        self.bind("<Configure>", lambda e: self._draw())
        self.configure(cursor="hand2", takefocus=1, highlightthickness=1,
                       highlightbackground=bg, highlightcolor=theme.ACCENT)
        self._draw()

    def _step(self, delta):
        try:
            idx = self.options.index(self.value) + delta
        except ValueError:
            idx = 0
        idx = int(clamp(idx, 0, len(self.options) - 1))
        self.set(self.options[idx], notify=True)
        return "break"

    def _click_key(self, _=None):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self._step(1)
        return "break"

    def set(self, value, notify=False):
        if value not in self.options:
            return
        self.value = value
        self._draw()
        if notify and self.command:
            self.command(value)

    def _bounds(self):
        w = self.winfo_width()
        if w <= 1:
            try:
                w = int(float(self.cget("width")))
            except (TypeError, ValueError):
                w = 1
        each = (w - 2 * self.pad) / max(1, len(self.options))
        return w, each

    def _click(self, event):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        w, each = self._bounds()
        idx = int((event.x - self.pad) // each) if each else 0
        idx = int(clamp(idx, 0, len(self.options) - 1))
        if self.options[idx] != self.value:
            self.value = self.options[idx]
            self._draw()
            if self.command:
                self.command(self.value)

    def _draw(self):
        self.delete("all")
        w, each = self._bounds()
        h = self.height
        paint.round_rect(self, 0, 0, w, h, h / 2, fill=theme.CARD_HI, outline="")
        try:
            idx = self.options.index(self.value)
        except ValueError:
            idx = 0
        x0 = self.pad + idx * each
        paint.round_rect(self, x0, self.pad, x0 + each, h - self.pad, (h - 2 * self.pad) / 2,
                         fill=theme.ACCENT, outline="")
        for i, label in enumerate(self.labels):
            color = theme.ON_ACCENT if i == idx else theme.MUTED
            self.create_text(self.pad + each * i + each / 2, h / 2 + 1, text=label,
                             font=self.font, fill=color)


class Chip(tk.Canvas):
    def __init__(self, master, text="", color=None, bg=None, font=None, padx=10, height=24):
        bg = bg or master["bg"]
        self.font = font or theme.font(8, "bold")
        w = text_width(text, self.font) + padx * 2
        super().__init__(master, bg=bg, width=w, height=height, highlightthickness=0, bd=0)
        self.text = text
        self.color = color or theme.ACCENT
        self.padx = padx
        self.h = height
        self._draw()

    def set(self, text=None, color=None):
        if text is not None:
            self.text = text
        if color is not None:
            self.color = color
        width = text_width(self.text, self.font) + self.padx * 2
        self.configure(width=width)
        self._draw()

    def _draw(self):
        self.delete("all")
        w = int(self.cget("width"))
        paint.round_rect(self, 0, 0, w, self.h, self.h / 2, fill=mix(self.color, theme.CARD, 0.82),
                         outline="")
        self.create_text(w / 2, self.h / 2 + 1, text=self.text, font=self.font, fill=self.color)


class ScrollFrame(tk.Frame):
    """Vertically scrolling area with a slim indicator."""

    def __init__(self, master, bg=None, **kwargs):
        bg = bg or theme.BG
        super().__init__(master, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bar = tk.Canvas(self, bg=bg, width=6, highlightthickness=0, bd=0)
        self.bar.pack(side="right", fill="y")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self._bind_wheel(self)

    def _on_inner(self, _=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._draw_bar()

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)
        self._draw_bar()

    def _bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._wheel, add="+")
        for child in widget.winfo_children():
            self._bind_wheel(child)

    def _wheel(self, event):
        if self.canvas.bbox("all") is None:
            return
        height = self.canvas.winfo_height()
        total = self.inner.winfo_reqheight()
        if total <= height:
            return
        self.canvas.yview_scroll(int(-event.delta / 120) * 2, "units")
        self._draw_bar()
        return "break"

    def _draw_bar(self):
        self.bar.delete("all")
        h = self.bar.winfo_height()
        if h <= 4:
            return
        total = max(1, self.inner.winfo_reqheight())
        if total <= h:
            return
        top_frac = self.canvas.yview()[0]
        thumb = max(24, h * h / total)
        y = top_frac * h
        self.bar.create_line(3, 0, 3, h, fill=theme.BG_SOFT, width=3)
        self.bar.create_line(3, y + 2, 3, min(h - 2, y + thumb), fill=theme.BORDER_HI, width=3,
                             capstyle="round")

    def bind_children_wheel(self):
        self._bind_wheel(self.inner)

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)
        self._draw_bar()


class StyledEntry(tk.Frame):
    def __init__(self, master, textvariable=None, placeholder="", width=28, bg=None,
                 icon=None, height=42, font=None):
        bg = bg or theme.BG
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, height=height, width=120, highlightthickness=0, bd=0)
        self.canvas.pack(fill="x")
        self.entry = tk.Entry(self.canvas, textvariable=textvariable, bd=0, relief="flat",
                              bg=theme.CARD_HI, fg=theme.TEXT, insertbackground=theme.ACCENT,
                              font=font or theme.font(11), highlightthickness=0)
        self._win = self.canvas.create_window(40, height / 2, window=self.entry, anchor="w", width=10)
        self.canvas.create_text(40, height / 2, text="", fill=theme.MUTED)
        self.height = height
        self.icon = icon
        self.placeholder = placeholder
        self._focused = False
        self.bind("<Configure>", self._redraw)
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)

    def _focus_in(self, _=None):
        self._focused = True
        self._redraw()

    def _focus_out(self, _=None):
        self._focused = False
        self._redraw()

    def _redraw(self, _=None):
        w = self.winfo_width()
        h = self.height
        if w <= 4:
            return
        self.canvas.delete("bg")
        self.canvas.configure(width=w)
        paint.round_rect(self.canvas, 0, 0, w, h, h / 2,
                         fill=theme.CARD_HI if not self._focused else mix(theme.CARD_HI, theme.ACCENT, 0.12),
                         outline="", tags="bg")
        paint.round_rect(self.canvas, 0, 0, w, h, h / 2, fill="",
                         outline=theme.ACCENT if self._focused else theme.BORDER, tags="bg")
        self.canvas.tag_lower("bg")
        if self.icon:
            draw_icon(self.canvas, self.icon, 22, h / 2, 15, theme.MUTED, 1.8, tags="bg")
        self.canvas.coords(self._win, 40, h / 2)
        self.canvas.itemconfigure(self._win, width=max(20, w - 60))

    def get(self):
        return self.entry.get()

    def focus(self):
        self.entry.focus_set()


class GradientCard(tk.Canvas):
    """Rounded card with a real PIL gradient and soft glow. Best visual quality."""

    def __init__(self, master, top=None, bottom=None, radius=22,
                 border=None, glow=None, glow_xy=(0.78, 0.25), **kwargs):
        super().__init__(master, bg=master["bg"], highlightthickness=0, bd=0, **kwargs)
        self.top_color = top or theme.CARD_HI
        self.bottom_color = bottom or theme.CARD
        self.radius = radius
        self.border = border or theme.BORDER
        self.glow_color = glow
        self.glow_xy = glow_xy
        self._photo = None
        self._job = None
        self.bind("<Configure>", self._schedule)

    def set_colors(self, top, bottom, glow=None):
        self.top_color, self.bottom_color, self.glow_color = top, bottom, glow
        self._schedule()

    def _schedule(self, _=None):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(90, self._render)

    def _render(self):
        from PIL import Image, ImageDraw, ImageTk
        from ..utils import hex_to_rgb
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8 or h < 8:
            return
        self._job = None
        img = Image.new("RGB", (w, h), self.top_color)
        draw = ImageDraw.Draw(img)
        top, bottom = hex_to_rgb(self.top_color), hex_to_rgb(self.bottom_color)
        for y in range(h):
            t = y / max(1, h - 1)
            draw.line((0, y, w, y), fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
        if self.glow_color:
            overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            od = ImageDraw.Draw(overlay)
            gx, gy = self.glow_xy[0] * w, self.glow_xy[1] * h
            gr = max(w, h) * 0.42
            gc = hex_to_rgb(self.glow_color)
            for i in range(26, 0, -1):
                frac = i / 26.0
                rad = gr * frac
                alpha = int(26 * (1 - frac) ** 1.6)
                od.ellipse((gx - rad, gy - rad * 0.8, gx + rad, gy + rad * 0.8),
                           fill=gc + (alpha,))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        radius = theme.radius(self.radius)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        ImageDraw.Draw(out).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius,
                                              outline=self.border, width=1)
        self._photo = ImageTk.PhotoImage(out)
        self.delete("bgimg")
        self.create_image(0, 0, anchor="nw", image=self._photo, tags="bgimg")
        self.tag_lower("bgimg")


def label(master, text="", size=10, weight="normal", fg=None, bg=None, **kwargs):
    return tk.Label(master, text=text, font=theme.font(size, weight), fg=fg or theme.TEXT,
                    bg=bg or master["bg"], **kwargs)


def hline(master, color=None, height=1, bg=None):
    return tk.Frame(master, bg=color or theme.BORDER, height=height)
