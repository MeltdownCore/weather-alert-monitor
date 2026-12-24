"""Changelog page: reads CHANGELOG.md that ships with the app."""
from __future__ import annotations

import re
import tkinter as tk
import webbrowser

from .. import config, i18n, theme
from . import paint
from .icons import draw_icon
from .widgets import RoundCard, ScrollFrame, label


def parse_markdown(text: str):
    """Very small renderer for the changelog format."""
    blocks = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            blocks.append(("space", ""))
            continue
        if line.startswith("### "):
            blocks.append(("h3", line[4:].strip()))
        elif line.startswith("## "):
            blocks.append(("h2", line[3:].strip()))
        elif line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
        elif line.lstrip().startswith(("- ", "* ")):
            blocks.append(("li", line.lstrip()[2:].strip()))
        elif re.match(r"^\d+\.\s", line.lstrip()):
            blocks.append(("li", line.lstrip()))
        else:
            blocks.append(("p", line.strip()))
    return blocks


def plain(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text.replace("**", "")


class ChangelogPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("changelog.title"), 16, "bold", theme.TEXT).pack(side="left")
        self.version_chip = tk.Label(head, text=i18n.t("changelog.version", version=config.VERSION),
                                     font=theme.font(8, "bold"),
                                     fg=theme.ACCENT, bg=theme.BG)
        self.version_chip.pack(side="left", padx=10)

        card = RoundCard(self, radius=18, pad=22)
        card.grid(row=1, column=0, sticky="nsew")
        badge = tk.Canvas(card.body, height=54, bg=card.fill, highlightthickness=0, bd=0)
        badge.pack(fill="x")
        paint.round_rect(badge, 0, 6, 54, 48, 14, fill=theme.ACCENT, outline="")
        draw_icon(badge, "changelog", 27, 27, 22, "#FFFFFF", 1.8)
        label(card.body, config.APP_NAME, 15, "bold", theme.TEXT, bg=card.fill).pack(anchor="w",
                                                                                   padx=70)
        label(card.body, i18n.t("changelog.subtitle"), 8, fg=theme.MUTED, bg=card.fill).pack(anchor="w",
                                                                                          padx=70)
        self.trailer_link = tk.Label(card.body, text="▶ " + i18n.t("changelog.trailer"),
                                     font=theme.font(9, "bold"), fg=theme.ACCENT, bg=card.fill,
                                     cursor="hand2", anchor="w")
        self.trailer_link.pack(anchor="w", padx=70, pady=(8, 0))
        self.trailer_link.bind("<Button-1>", lambda e: self._open_trailer())
        self.trailer_link.bind("<Return>", lambda e: self._open_trailer())
        self.scroll = ScrollFrame(card.body, bg=card.fill)
        self.scroll.pack(fill="both", expand=True, pady=(16, 0))
        self.fill_color = card.fill
        self._render()

    def _render(self):
        text = ""
        for candidate in (config.resource_path("CHANGELOG.md"), config.resource_path("..", "CHANGELOG.md")):
            try:
                text = candidate.read_text(encoding="utf-8")
                break
            except OSError:
                continue
        if not text:
            label(self.scroll.inner, i18n.t("changelog.missing"), 9, fg=theme.MUTED,
                  bg=self.fill_color).pack(anchor="w")
            return
        for kind, content in parse_markdown(text)[:400]:
            if kind == "space":
                tk.Frame(self.scroll.inner, bg=self.fill_color, height=6).pack(fill="x")
            elif kind == "h1":
                label(self.scroll.inner, plain(content), 17, "bold", theme.TEXT,
                      bg=self.fill_color).pack(anchor="w", pady=(8, 2))
            elif kind == "h2":
                tk.Frame(self.scroll.inner, bg=self.fill_color, height=10).pack(fill="x")
                label(self.scroll.inner, plain(content), 12, "bold", theme.ACCENT,
                      bg=self.fill_color).pack(anchor="w", pady=(8, 4))
                tk.Frame(self.scroll.inner, bg=theme.BORDER, height=1).pack(fill="x", pady=(0, 4))
            elif kind == "h3":
                label(self.scroll.inner, plain(content), 10, "bold", theme.TEXT_SOFT,
                      bg=self.fill_color).pack(anchor="w", pady=(6, 2))
            elif kind == "li":
                row = tk.Frame(self.scroll.inner, bg=self.fill_color)
                row.pack(fill="x", pady=1)
                tk.Label(row, text="•", font=theme.font(9, "bold"), fg=theme.ACCENT,
                         bg=self.fill_color).pack(side="left", anchor="n", padx=(2, 6))
                tk.Label(row, text=plain(content), font=theme.font(9), fg=theme.TEXT_SOFT,
                         bg=self.fill_color, anchor="w", justify="left", wraplength=760).pack(
                    side="left", fill="x", expand=True)
            else:
                label(self.scroll.inner, plain(content), 9, fg=theme.MUTED, bg=self.fill_color,
                      justify="left", wraplength=780).pack(anchor="w", pady=1)
        self.after(200, self.scroll.bind_children_wheel)

    def _open_trailer(self):
        try:
            webbrowser.open(config.TRAILER_URL)
        except Exception:
            pass

    def on_show(self):
        pass

    def on_hide(self):
        pass
