"""Alerts page: every alert, with control over Windows notifications."""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import filedialog

from .. import alert_text, diary, evidence, i18n, theme, toasts
from ..store import load_history, load_notification_log
from ..utils import fmt_temp, human_time_ago, mix, truncate
from . import paint
from .icons import draw_icon
from .widgets import (Chip, PillButton, RoundCard, ScrollFrame, Segmented,
                      Toggle, label)


CHECKLIST_ITEMS = {
    "tornado": ("Move to a small interior room on the lowest floor.",
                "Stay away from windows and doors.",
                "Take shoes, a helmet and your phone.",
                "Follow local officials until the warning ends."),
    "thunderstorm": ("Move indoors and stay away from windows.",
                     "Charge your phone and keep a torch ready.",
                     "Secure loose items outside.",
                     "Check on neighbours who live alone."),
    "flood": ("Move important items above the expected water level.",
              "Never drive or walk through moving water.",
              "Keep drains clear and prepare sandbags if you have them.",
              "Plan a route to higher ground."),
    "hurricane": ("Bring in or tie down loose outdoor objects.",
                  "Charge phones and power banks.",
                  "Store water, food and medicine for three days.",
                  "Know your nearest shelter and follow local orders."),
    "lightning": ("Go indoors or into a hard-top car now.",
                  "Stay away from trees, poles and open high ground.",
                  "Unplug sensitive electronics if you can do it safely.",
                  "Wait 30 minutes after the last thunder before going out."),
    "wind": ("Secure bins, garden furniture and loose objects.",
             "Park vehicles away from trees and weak walls.",
             "Charge phones in case of power cuts.",
             "Delay trips with high-sided vehicles."),
    "heat": ("Drink water often, even before you feel thirsty.",
             "Stay in shade or air conditioning at midday.",
             "Check older people, children and pets.",
             "Never leave people or pets in a parked car."),
    "cold": ("Cover hands, head and face when outside.",
             "Check heating, pipes and pets.",
             "Keep a blanket and warm drink ready.",
             "Check on older neighbours."),
    "snow": ("Charge your phone and check heating fuel.",
             "Keep a warm coat, boots and water in your car.",
             "Avoid unnecessary travel during heavy snow.",
             "Clear paths and check on neighbours."),
    "ice": ("Treat steps and paths if you have salt or sand.",
            "Avoid driving on untreated roads.",
            "Charge phones in case of power cuts.",
            "Wear shoes with good grip outside."),
    "smoke": ("Close windows and doors to keep smoke out.",
              "Reduce hard activity outside, especially for children and older people.",
              "Use an air filter or clean filter if you have one.",
              "Follow local air quality advice."),
    "river": ("Move people and valuables away from low river banks.",
              "Do not drive or walk through flooded roads.",
              "Watch river levels and local warnings.",
              "Be ready to move to higher ground."),
    "tide": ("Move valuables away from low waterfront areas.",
             "Avoid low coastal roads near high tide.",
             "Check local coastal flood advice.",
             "Watch wind and wave forecasts."),
    "asthma": ("Stay indoors with windows closed before and during the storm.",
               "Keep your reliever inhaler near you.",
               "Follow your asthma action plan.",
               "Seek help for breathing trouble."),
    "soil": ("Water deeply in the early morning or evening.",
             "Cover or bring in tender plants before frost.",
             "Add mulch to keep soil moisture.",
             "Check young plants and seedlings."),
    "solar": ("Plan heavy electricity use for sunnier hours.",
              "Charge batteries while the sun shines.",
              "Check panels for snow or dirt.",
              "Expect lower output on cloudy days."),
    "fire": ("Close windows and doors to keep smoke out.",
             "Pack medicine, documents, water and a phone charger.",
             "Know your evacuation route and follow officials.",
             "Keep your phone charged and car fuel ready."),
    "space": ("Charge phones and power banks.",
              "Have a torch, battery radio and spare medicine.",
              "Protect sensitive electronics from power cuts.",
              "Expect possible GPS and radio problems."),
    "rain": ("Check drains, gutters and low entrances.",
             "Move valuables away from low floors.",
             "Avoid underpasses and roads with standing water.",
             "Keep a raincoat and torch ready."),
    "default": ("Follow local official advice.",
                "Charge your phone and keep a torch ready.",
                "Check on people who live alone.",
                "Prepare water, medicine and warm clothes."),
}


def checklist_for(category: str) -> tuple[str, ...]:
    if category in CHECKLIST_ITEMS:
        return CHECKLIST_ITEMS[category]
    if category in ("change", "event"):
        return CHECKLIST_ITEMS["rain"]
    return CHECKLIST_ITEMS["default"]


class EvidenceDialog(tk.Toplevel):
    """Dialog to save a note and photos for one alert."""

    def __init__(self, app, alert, on_done):
        super().__init__(app)
        self.app = app
        self.alert = alert
        self.on_done = on_done
        self.photos = []
        self.title(i18n.t("evidence.dialog_title"))
        self.configure(bg=theme.BG)
        self.transient(app)
        self.grab_set()
        self.geometry("560x430")
        body = tk.Frame(self, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=20, pady=16)
        label(body, i18n.t("evidence.dialog_title"), 14, "bold", theme.TEXT,
              bg=theme.BG).pack(anchor="w")
        view = alert_text.localized(alert)
        label(body, view.title, 10, "bold", theme.TEXT_SOFT,
              bg=theme.BG).pack(anchor="w", pady=(4, 0))
        if view.headline:
            label(body, view.headline, 8, fg=theme.MUTED, bg=theme.BG,
                  wraplength=500, justify="left").pack(anchor="w", pady=(2, 8))
        label(body, i18n.t("evidence.note"), 8, "bold", theme.MUTED,
              bg=theme.BG).pack(anchor="w")
        self.note = tk.Text(body, height=6, bg=theme.CARD_HI, fg=theme.TEXT,
                            insertbackground=theme.ACCENT, relief="flat", font=theme.font(9),
                            highlightthickness=1, highlightbackground=theme.BORDER,
                            highlightcolor=theme.ACCENT, wrap="word")
        self.note.pack(fill="x", pady=(4, 8))
        row = tk.Frame(body, bg=theme.BG)
        row.pack(fill="x")
        PillButton(row, i18n.t("evidence.add_photos"), command=self._pick_photos,
                   height=30, variant="soft", font=theme.font(8, "bold")).pack(side="left")
        self.photo_note = label(row, i18n.t("evidence.no_photos"), 8, fg=theme.MUTED,
                                bg=theme.BG)
        self.photo_note.pack(side="left", padx=(10, 0))
        self.status = label(body, "", 8, fg=theme.WARN, bg=theme.BG,
                            wraplength=500, justify="left")
        self.status.pack(anchor="w", pady=(8, 0))
        buttons = tk.Frame(body, bg=theme.BG)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        PillButton(buttons, i18n.t("evidence.save"), command=self._save, height=32,
                   variant="primary", font=theme.font(8, "bold")).pack(side="right")
        PillButton(buttons, i18n.t("common.cancel"), command=self._close, height=32,
                   variant="ghost", font=theme.font(8, "bold")).pack(side="right", padx=(0, 8))

    def _pick_photos(self):
        paths = filedialog.askopenfilenames(
            parent=self, title=i18n.t("evidence.add_photos"),
            filetypes=[(i18n.t("evidence.images"), "*.jpg *.jpeg *.png *.gif *.webp"),
                       (i18n.t("common.all_files"), "*.*")])
        if paths:
            self.photos = list(paths)[:6]
            self.photo_note.config(text=i18n.t("evidence.photo_count", count=len(self.photos)),
                                   fg=theme.OK)

    def _save(self):
        note = self.note.get("1.0", "end").strip()
        if not note and not self.photos:
            self.status.config(text=i18n.t("evidence.need_note"))
            return
        place = dict(self.app.settings.place)
        place_key = str(self.alert.extra.get("place_key") or "")
        if place_key:
            for candidate in self.app.settings.places:
                if self.app.settings.place_key(candidate) == place_key:
                    place = dict(candidate)
                    break
        try:
            entry = evidence.add_entry(self.alert, place, note,
                                       self.photos, title=self.alert.title)
        except Exception as exc:
            self.status.config(text=str(exc))
            return
        if entry.get("photo_errors"):
            try:
                toasts.show_toast(i18n.t("evidence.title"),
                                  "; ".join(entry["photo_errors"])[:200])
            except Exception:
                pass
        self._close()
        if self.on_done:
            self.on_done()

    def _close(self):
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass


class AlertCard(tk.Frame):
    def __init__(self, master, alert, bg=theme.CARD, on_evidence=None,
                 on_ack=None, acknowledged=False):
        super().__init__(master, bg=bg)
        self.alert = alert
        self.bg = bg
        self.expanded = False
        color = theme.SEVERITY_COLOR.get(alert.severity, theme.WARN)
        self.color = color

        self.top = tk.Frame(self, bg=bg)
        self.top.pack(fill="x", padx=14, pady=(12, 10))
        self.stripe = tk.Frame(self.top, bg=color, width=4, height=44)
        self.stripe.pack(side="left", fill="y", padx=(0, 12))
        self.stripe.pack_propagate(False)
        icon = tk.Canvas(self.top, width=34, height=34, bg=bg, highlightthickness=0, bd=0)
        icon.pack(side="left", pady=(4, 0))
        paint.round_rect(icon, 0, 0, 34, 34, 10, fill=mix(color, bg, 0.82), outline="")
        draw_icon(icon, alert.icon, 17, 17, 19, color, 1.8)
        text = tk.Frame(self.top, bg=bg)
        text.pack(side="left", fill="x", expand=True, padx=(10, 0))
        view = alert_text.localized(alert)
        title = tk.Label(text, text=view.title, font=theme.font(11, "bold"), fg=theme.TEXT,
                         bg=bg, anchor="w", justify="left")
        title.pack(anchor="w")
        meta = f"{theme.SEVERITY_LABEL.get(alert.severity, '')} · {view.source}"
        if alert.onset:
            meta += f" · {alert.onset.replace('T', ' ')[:16]}"
        if alert.extra.get("delayed"):
            meta += " · " + i18n.t("alerts.delayed")
        tk.Label(text, text=meta, font=theme.font(8), fg=theme.MUTED, bg=bg,
                 anchor="w").pack(anchor="w", pady=(2, 0))
        Chip(self.top, theme.SEVERITY_LABEL.get(alert.severity, "Alert").upper(),
             color, bg=bg, height=22).pack(side="right", padx=(8, 0))
        self.more = PillButton(self.top, i18n.t("alerts.details"), command=self.toggle,
                               height=28, variant="ghost",
                               font=theme.font(8, "bold"))
        self.more.pack(side="right", padx=(8, 0))
        if on_ack is not None and acknowledged:
            Chip(self.top, i18n.t("alerts.acknowledged"), theme.OK, bg=bg,
                 height=22).pack(side="right", padx=(8, 0))
        elif on_ack is not None and getattr(alert, "rank", 0) >= 2:
            PillButton(self.top, i18n.t("alerts.acknowledge"), command=on_ack,
                       height=28, variant="soft", icon="check",
                       font=theme.font(8, "bold")).pack(side="right", padx=(8, 0))
        if on_evidence is not None:
            PillButton(self.top, i18n.t("evidence.log"), command=on_evidence,
                       height=28, variant="ghost",
                       font=theme.font(8, "bold")).pack(side="right", padx=(8, 0))

        self.body = tk.Frame(self, bg=bg)
        self.detail_frames = []
        self._build_body()

    def _build_body(self):
        alert = self.alert
        view = alert_text.localized(alert)
        pad = tk.Frame(self.body, bg=self.bg)
        pad.pack(fill="x", padx=(30, 16), pady=(0, 12))
        if view.headline:
            l = tk.Label(pad, text=view.headline, font=theme.font(9, "bold"), fg=theme.TEXT_SOFT,
                         bg=self.bg, anchor="w", justify="left", wraplength=760)
            l.pack(anchor="w", pady=(0, 4))
            self.detail_frames.append(l)
        if view.description:
            l = tk.Label(pad, text=view.description, font=theme.font(9), fg=theme.MUTED,
                         bg=self.bg, anchor="w", justify="left", wraplength=760)
            l.pack(anchor="w", pady=(0, 4))
            self.detail_frames.append(l)
        if view.instruction:
            l = tk.Label(pad, text=i18n.t("alerts.what_to_do") + ": " + view.instruction,
                         font=theme.font(9),
                         fg=theme.TEXT_SOFT, bg=self.bg, anchor="w", justify="left", wraplength=760)
            l.pack(anchor="w", pady=(0, 6))
            self.detail_frames.append(l)
        link = tk.Label(pad, text=i18n.t("alerts.open_source"), font=theme.font(8, "bold"),
                        fg=theme.ACCENT, bg=self.bg, cursor="hand2")
        link.pack(anchor="w")
        link.bind("<Button-1>", lambda e: self._open_link())
        self.detail_frames.append(link)

    def _open_link(self):
        import webbrowser
        try:
            webbrowser.open(self.alert.link or "https://open-meteo.com")
        except Exception:
            pass

    def toggle(self):
        self.expanded = not self.expanded
        if self.expanded:
            self.body.pack(fill="x")
            self.more.set_text(i18n.t("alerts.hide"))
        else:
            self.body.pack_forget()
            self.more.set_text(i18n.t("alerts.details"))

    def set_wraplength(self, width):
        for frame in self.detail_frames:
            try:
                frame.configure(wraplength=max(240, width))
            except tk.TclError:
                pass


class AlertsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self.cards = []
        self.filter = "all"

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("alerts.active"), 16, "bold", theme.TEXT).pack(side="left")
        self.count_chip = Chip(head, i18n.count_text(0), theme.MUTED, bg=theme.BG)
        self.count_chip.pack(side="left", padx=10)
        self.test_btn = PillButton(head, i18n.t("alerts.test"), command=self._test_toast,
                                   variant="ghost", icon="bell", height=34, font=theme.font(8, "bold"))
        self.test_btn.pack(side="right")
        self.coverage_label = label(self, "", 8, fg=theme.MUTED, bg=theme.BG,
                                    justify="left", wraplength=900)
        self.coverage_label.grid(row=0, column=0, sticky="w", pady=(42, 0))
        self.grid_rowconfigure(0, minsize=64)

        controls = RoundCard(self, radius=16, pad=12)
        controls.grid(row=1, column=0, sticky="ew", pady=(30, 10))
        row = tk.Frame(controls.body, bg=controls.fill)
        row.pack(fill="x")
        label(row, i18n.t("alerts.notifications"), 9, "bold", theme.TEXT,
              bg=controls.fill).pack(side="left")
        self.toggle_notify = Toggle(row, self.app.settings.get("notifications", True),
                                    self._set_notify, bg=controls.fill)
        self.toggle_notify.pack(side="left", padx=(8, 0))
        label(row, i18n.t("alerts.sounds"), 9, "bold", theme.TEXT,
              bg=controls.fill).pack(side="left", padx=(22, 0))
        self.toggle_sound = Toggle(row, self.app.settings.get("sound_enabled", True),
                                   self._set_sound, bg=controls.fill)
        self.toggle_sound.pack(side="left", padx=(8, 0))
        self.filter_seg = Segmented(row, [("all", i18n.t("alerts.all")),
                                          ("severe", i18n.t("alerts.severe")),
                                          ("official", i18n.t("alerts.official")),
                                          ("forecast", i18n.t("alerts.forecast"))],
                                    "all", self._set_filter, bg=controls.fill, height=30,
                                    font=theme.font(8, "bold"))
        self.filter_seg.pack(side="right")

        self.scroll = ScrollFrame(self, bg=theme.BG)
        self.scroll.grid(row=2, column=0, sticky="nsew")
        self.empty = None

    def _update_coverage(self):
        cov = getattr(self.app, "official_coverage", None) or {}
        feeds = cov.get("feeds") or []
        ids = cov.get("feed_ids") or []
        if feeds:
            parts = []
            for idx, feed in enumerate(feeds):
                key = ("official." + str(ids[idx]).lower()) if idx < len(ids) else ""
                label_text = i18n.t(key) if key else feed
                parts.append(feed if not label_text or label_text == key else label_text)
            text = i18n.t("alerts.coverage_official", feeds=" · ".join(parts))
            if cov.get("error"):
                text += " · " + i18n.t("alerts.coverage_unavailable")
                self.coverage_label.config(text=text, fg=theme.WARN)
            else:
                self.coverage_label.config(text=text, fg=theme.MUTED)
        else:
            self.coverage_label.config(text=i18n.t("alerts.coverage_none"), fg=theme.MUTED_DIM)

    # ------------------------------------------------------------------
    def _set_notify(self, value):
        self.app.settings.set("notifications", value)
        self.app.settings.save()

    def _set_sound(self, value):
        self.app.settings.set("sound_enabled", value)
        self.app.settings.save()
        self.app.sound_btn.set_icon("sound" if value else "mute")

    def _set_filter(self, value):
        self.filter = value
        self._render()

    def _test_toast(self):
        ok = toasts.show_test_toast()
        if self.app.overlay is not None:
            from ..alerts import Alert
            demo = Alert(id="test", title="Test notification sent" if ok else "Toast test failed",
                         category="other", severity="moderate", source="Weather Alert Monitor",
                         headline="This is how your weather alerts will look.", icon="bell")
            self.app.overlay.show(demo)
        self.app.play_alert_sound("generic")

    def on_show(self):
        self.refresh_data()

    def on_hide(self):
        pass

    def on_place_changed(self):
        self.refresh_data()

    def refresh_data(self):
        self._render()

    def _render(self):
        for card in self.cards:
            card.destroy()
        self.cards = []
        for child in self.scroll.inner.winfo_children():
            child.destroy()
        self._update_coverage()
        alerts = list(self.app.alerts)
        if self.filter == "severe":
            alerts = [a for a in alerts if a.rank >= 2]
        elif self.filter == "official":
            alerts = [a for a in alerts if not a.derived]
        elif self.filter == "forecast":
            alerts = [a for a in alerts if a.derived]
        self.count_chip.set(i18n.count_text(len(alerts)),
                            theme.EXTREME if alerts else theme.OK)
        self._render_missed()
        self._render_checklist(alerts)
        if not alerts:
            self._render_empty()
            self._render_history()
            self._render_notify_log()
            self._render_diary()
            self._render_evidence()
            self.scroll.bind_children_wheel()
            return
        width = max(400, self.scroll.winfo_width() - 40)
        for alert in alerts:
            holder = RoundCard(self.scroll.inner, radius=16, pad=10)
            holder.pack(fill="x", pady=(0, 10))
            card = AlertCard(holder.body, alert, bg=holder.fill,
                             on_evidence=lambda a=alert: EvidenceDialog(self.app, a, self.refresh_data),
                             on_ack=(lambda a=alert: self.app.acknowledge_alert(a))
                             if hasattr(self.app, "acknowledge_alert") else None,
                             acknowledged=bool(getattr(self.app, "is_acknowledged",
                                                        lambda a: False)(alert)))
            card.pack(fill="x")
            card.set_wraplength(width * 0.72)
            self.cards.append(holder)
        self.scroll.bind_children_wheel()
        self._render_history()
        self._render_notify_log()
        self._render_diary()
        self._render_evidence()

    def _render_checklist(self, alerts):
        severe = next((alert for alert in alerts if getattr(alert, "rank", 0) >= 2), None)
        if severe is None:
            return
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(0, 10))
        body = holder.body
        head = tk.Frame(body, bg=holder.fill)
        head.pack(fill="x")
        label(head, i18n.t("checklist.title"), 9, "bold", theme.TEXT,
              bg=holder.fill).pack(side="left")
        label(head, theme.SEVERITY_LABEL.get(severe.severity, "").upper(), 8, "bold",
              theme.SEVERITY_COLOR.get(severe.severity, theme.WARN),
              bg=holder.fill).pack(side="right")
        label(body, i18n.t("checklist.for", title=truncate(severe.title, 70)), 8,
              fg=theme.MUTED, bg=holder.fill).pack(anchor="w", pady=(2, 4))
        done = dict(self.app.settings.get("checklist_done", {}) or {})
        signature = severe.signature()
        vars_box = []
        for index, item in enumerate(checklist_for(severe.category)):
            key = f"{signature}|{index}"
            var = tk.BooleanVar(value=bool(done.get(key)))
            checkbox = tk.Checkbutton(
                body, text=item, variable=var, anchor="w", justify="left",
                bg=holder.fill, fg=theme.TEXT_SOFT, selectcolor=theme.CARD_HI,
                activebackground=holder.fill, activeforeground=theme.TEXT,
                highlightthickness=0, bd=0, font=theme.font(9), wraplength=720,
                command=lambda k=key, v=var: self._save_check(k, v.get()))
            checkbox.pack(fill="x", anchor="w", pady=1)
            vars_box.append(var)
        holder._check_vars = vars_box
        self.cards.append(holder)

    def _save_check(self, key, value):
        done = dict(self.app.settings.get("checklist_done", {}) or {})
        active = {alert.signature() for alert in (getattr(self.app, "alerts", None) or [])}
        if active:
            # Keep the stored list small: drop ticks for alerts that are no longer active.
            done = {k: v for k, v in done.items()
                    if str(k).rsplit("|", 1)[0] in active}
        if value:
            done[key] = True
        else:
            done.pop(key, None)
        self.app.settings.set("checklist_done", done)
        self.app.settings.save()

    def _render_evidence(self):
        rows = evidence.load_entries()
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(2, 10))
        body = holder.body
        head = tk.Frame(body, bg=holder.fill)
        head.pack(fill="x")
        label(head, i18n.t("evidence.title"), 9, "bold", theme.MUTED,
              bg=holder.fill).pack(side="left")
        if rows:
            PillButton(head, i18n.t("evidence.export_all"), command=self._export_all_evidence,
                       height=26, variant="ghost",
                       font=theme.font(7, "bold")).pack(side="right")
        if not rows:
            label(body, i18n.t("evidence.empty"), 8, fg=theme.MUTED_DIM,
                  bg=holder.fill, wraplength=720,
                  justify="left").pack(anchor="w", pady=(4, 0))
            self.cards.append(holder)
            return
        for row in rows[:30]:
            line = tk.Frame(body, bg=holder.fill)
            line.pack(fill="x", pady=2)
            left = tk.Frame(line, bg=holder.fill)
            left.pack(side="left", fill="x", expand=True)
            title = str(row.get("title") or "Storm evidence")
            label(left, truncate(title, 58), 9, "bold", theme.TEXT_SOFT,
                  bg=holder.fill).pack(anchor="w")
            bits = [str(row.get("date") or ""), str(row.get("place_name") or "")]
            photos = len(row.get("photos") or [])
            if photos:
                bits.append(i18n.t("evidence.photo_count", count=photos))
            if row.get("note"):
                bits.append(truncate(str(row.get("note")).replace("\n", " "), 60))
            label(left, " · ".join(b for b in bits if b), 8, fg=theme.MUTED,
                  bg=holder.fill).pack(anchor="w")
            PillButton(line, i18n.t("evidence.delete"),
                       command=lambda eid=str(row.get("id")): self._delete_evidence(eid),
                       height=26, variant="ghost", font=theme.font(7)).pack(side="right", padx=(6, 0))
            PillButton(line, i18n.t("evidence.export"),
                       command=lambda eid=str(row.get("id")): self._export_evidence(eid),
                       height=26, variant="ghost", font=theme.font(7, "bold")).pack(side="right")
        self.cards.append(holder)

    def _export_evidence(self, entry_id: str):
        path = filedialog.asksaveasfilename(
            parent=self, title=i18n.t("evidence.export"), defaultextension=".html",
            initialfile=f"storm-evidence-{entry_id}.html",
            filetypes=[("HTML", "*.html"), (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            evidence.export_report(entry_id, path)
            toasts.show_toast(i18n.t("evidence.title"), i18n.t("evidence.exported"))
        except Exception as exc:
            toasts.show_toast(i18n.t("evidence.title"), str(exc))

    def _export_all_evidence(self):
        path = filedialog.asksaveasfilename(
            parent=self, title=i18n.t("evidence.export_all"), defaultextension=".html",
            initialfile="storm-evidence-all.html",
            filetypes=[("HTML", "*.html"), (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            evidence.export_all(None, path)
            toasts.show_toast(i18n.t("evidence.title"), i18n.t("evidence.exported"))
        except Exception as exc:
            toasts.show_toast(i18n.t("evidence.title"), str(exc))

    def _delete_evidence(self, entry_id: str):
        if evidence.remove_entry(entry_id):
            self.refresh_data()

    def _render_missed(self):
        cutoff = time.time() - 7 * 86400
        rows = [r for r in load_history(200)
                if r.get("missed") and float(r.get("t") or 0) >= cutoff]
        if not rows:
            return
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(0, 10))
        label(holder.body, i18n.t("alerts.missed_title"), 9, "bold", theme.WARN,
              bg=holder.fill).pack(anchor="w")
        label(holder.body, i18n.t("alerts.missed_note"), 8, fg=theme.MUTED,
              bg=holder.fill).pack(anchor="w", pady=(2, 4))
        for row in reversed(rows[-6:]):
            line = tk.Frame(holder.body, bg=holder.fill)
            line.pack(fill="x", pady=1)
            title = truncate(alert_text.localize(str(row.get("title") or "Alert")), 58)
            where = alert_text.localize(row.get("place") or row.get("source") or "")
            label(line, f"{title} · {where}" if where else title, 9, fg=theme.TEXT_SOFT,
                  bg=holder.fill).pack(side="left")
            label(line, i18n.t("alerts.missed_badge"), 8, "bold", theme.WARN,
                  bg=holder.fill).pack(side="right")
        self.cards.append(holder)
        self.scroll.bind_children_wheel()

    def _render_history(self):
        rows = load_history(8)
        if not rows:
            return
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(2, 10))
        label(holder.body, i18n.t("alerts.history"), 9, "bold", theme.MUTED,
              bg=holder.fill).pack(anchor="w", pady=(0, 6))
        for row in reversed(rows):
            line = tk.Frame(holder.body, bg=holder.fill)
            line.pack(fill="x", pady=2)
            left = tk.Frame(line, bg=holder.fill)
            left.pack(side="left", fill="x", expand=True)
            label(left, truncate(alert_text.localize(str(row.get("title") or "Alert")), 60), 9, "bold",
                  theme.TEXT_SOFT, bg=holder.fill).pack(anchor="w")
            when = human_time_ago(max(0, time.time() - float(row.get("t") or 0)))
            where = alert_text.localize(row.get("place") or row.get("source") or "")
            extra = ""
            if row.get("delayed"):
                extra = " · " + i18n.t("alerts.delayed")
            elif row.get("missed"):
                extra = " · " + i18n.t("alerts.missed_badge")
            label(left, f"{where} · {when}{extra}", 8, fg=theme.MUTED, bg=holder.fill).pack(anchor="w")
            color = theme.SEVERITY_COLOR.get(str(row.get("severity")), theme.ACCENT)
            tk.Label(line, text=theme.SEVERITY_LABEL.get(str(row.get("severity")), ""),
                     font=theme.font(8, "bold"), fg=color, bg=holder.fill).pack(side="right")
        self.scroll.bind_children_wheel()

    def _render_empty(self):
        holder = RoundCard(self.scroll.inner, radius=18, pad=28)
        holder.pack(fill="x", pady=(0, 10))
        body = holder.body
        cv = tk.Canvas(body, height=90, bg=holder.fill, highlightthickness=0, bd=0)
        cv.pack(fill="x")
        draw_icon(cv, "shield", 44, 44, 44, theme.OK, 2.0)
        label(body, i18n.t("alerts.all_clear"), 15, "bold", theme.TEXT,
              bg=holder.fill).pack(anchor="w", pady=(4, 2))
        place = self.app.settings.place.get("name", "your area")
        label(body, i18n.t("alerts.all_clear_note", place=place), 9, fg=theme.MUTED,
              bg=holder.fill).pack(anchor="w")
        label(body, i18n.t("alerts.monitor_note",
                           minutes=self.app.settings.get("refresh_minutes", 5)), 9,
              fg=theme.MUTED_DIM, bg=holder.fill, wraplength=700,
              justify="left").pack(anchor="w", pady=(6, 0))
        self.cards.append(holder)

    def _render_notify_log(self):
        rows = load_notification_log(8)
        if not rows:
            return
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(2, 10))
        label(holder.body, i18n.t("alerts.log"), 9, "bold", theme.MUTED,
              bg=holder.fill).pack(anchor="w")
        label(holder.body, i18n.t("alerts.log_note"), 8, fg=theme.MUTED_DIM,
              bg=holder.fill, justify="left", wraplength=720).pack(anchor="w", pady=(2, 6))
        for row in rows:
            reason = str(row.get("reason") or "sent")
            line = tk.Frame(holder.body, bg=holder.fill)
            line.pack(fill="x", pady=1)
            label(line, truncate(alert_text.localize(str(row.get("title") or "Alert")), 58), 9,
                  fg=theme.TEXT_SOFT, bg=holder.fill).pack(side="left")
            when = human_time_ago(max(0, time.time() - float(row.get("t") or 0)))
            color = theme.OK if reason == "sent" else theme.WARN
            reason_text = i18n.t(f"alerts.reason_{reason}")
            if row.get("delayed"):
                reason_text += " · " + i18n.t("alerts.delayed")
            label(line, f"{reason_text} · {when}", 8, "bold", color,
                  bg=holder.fill).pack(side="right")
            if reason == "failed" and row.get("error"):
                label(holder.body, i18n.t("alerts.failed_detail", error=str(row.get("error"))[:120]),
                      8, fg=theme.EXTREME, bg=holder.fill,
                      wraplength=700, justify="left").pack(anchor="w", padx=(0, 0))
        self.cards.append(holder)

    def _render_diary(self):
        place = self.app.settings.place
        rows = diary.entries(place, 7)
        records = diary.records(place)
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(2, 10))
        head = tk.Frame(holder.body, bg=holder.fill)
        head.pack(fill="x")
        label(head, i18n.t("alerts.diary"), 9, "bold", theme.MUTED,
              bg=holder.fill).pack(side="left")
        PillButton(head, i18n.t("alerts.export_diary"), command=self._export_diary,
                   height=26, variant="ghost",
                   font=theme.font(7, "bold")).pack(side="right")
        if not rows:
            label(holder.body, i18n.t("alerts.diary_empty"), 8, fg=theme.MUTED_DIM,
                  bg=holder.fill).pack(anchor="w", pady=(4, 0))
            self.cards.append(holder)
            return
        parts = []
        unit = self.app.settings.temp_unit()
        for key, title in (("hottest", i18n.t("alerts.record_hot")),
                           ("coldest", i18n.t("alerts.record_cold")),
                           ("wettest", i18n.t("alerts.record_wet")),
                           ("windiest", i18n.t("alerts.record_wind"))):
            rec = records.get(key)
            if not rec:
                continue
            if key in ("hottest", "coldest"):
                value = f"{fmt_temp(rec['value'], unit, 1)}°"
            elif key == "wettest":
                value = f"{rec['value']:.1f} mm"
            else:
                value = f"{rec['value']:.0f} km/h"
            parts.append(f"{title} {value} ({rec['date']})")
        if parts:
            label(holder.body, " · ".join(parts), 8, fg=theme.ACCENT2, bg=holder.fill,
                  justify="left", wraplength=760).pack(anchor="w", pady=(3, 6))
        label(holder.body, i18n.t("alerts.diary_source_note"), 7, fg=theme.MUTED_DIM,
              bg=holder.fill, justify="left", wraplength=760).pack(anchor="w", pady=(0, 4))
        for row in rows:
            line = tk.Frame(holder.body, bg=holder.fill)
            line.pack(fill="x", pady=1)
            date_text = str(row.get("date") or "—")
            if row.get("source") == "station":
                date_text += " · " + i18n.t("alerts.diary_station")
            label(line, date_text, 8, fg=theme.TEXT_SOFT,
                  bg=holder.fill).pack(side="left")
            hi = row.get("tmax")
            lo = row.get("tmin")
            temps = (f"{fmt_temp(hi, unit)}° / {fmt_temp(lo, unit)}°"
                     if isinstance(hi, (int, float)) and isinstance(lo, (int, float)) else "—")
            label(line, temps, 8, fg=theme.MUTED, bg=holder.fill).pack(side="left", padx=(18, 0))
            rain = row.get("rain")
            label(line, f"{rain:.1f} mm" if isinstance(rain, (int, float)) else "—", 8,
                  fg=theme.ACCENT, bg=holder.fill).pack(side="left", padx=(18, 0))
            alert_count = int(row.get("alerts") or 0)
            alert_text = (i18n.t("alerts.diary_alert_one") if alert_count == 1
                          else i18n.t("alerts.diary_alerts", count=alert_count))
            label(line, alert_text, 8,
                  fg=theme.MUTED_DIM, bg=holder.fill).pack(side="right")
        self.cards.append(holder)

    def _export_diary(self):
        path = filedialog.asksaveasfilename(
            parent=self, title=i18n.t("alerts.export_diary"), defaultextension=".csv",
            initialfile="weather-diary.csv", filetypes=[("CSV", "*.csv"),
                                                        (i18n.t("common.all_files"), "*.*")])
        if not path:
            return
        try:
            count = diary.export_csv(path)
            toasts.show_toast(i18n.t("alerts.diary"),
                              i18n.t("alerts.diary_saved", count=count))
        except OSError as exc:
            toasts.show_toast(i18n.t("alerts.diary"), str(exc))
