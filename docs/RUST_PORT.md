# Rust port plan

A full Rust rewrite is not part of release 1.5.5. This page records what the
port needs and the order that keeps the Python app shippable at every step.

## Why 1.5.5 is still Python

- The app has 63 modules and about 28,000 lines of Python, with a Tkinter UI,
  a PyInstaller build, 8 languages and 886 offline checks.
- The build PC has no Rust toolchain: `cargo`, `rustc` and `rustup` are not
  installed, and there is no MSVC Build Tools or MinGW linker to link a
  Windows binary. Installing them is a separate, large change to the PC.
- A rewrite replaces every module and every check. It cannot be done as a
  small patch to the current release.

## Target layout

One Cargo workspace under `rust/`:

| Crate | Owns | Python modules it replaces |
| --- | --- | --- |
| `wam-core` | data types, units, geocoding, weather and air quality | `api.py`, `official.py`, `alerts.py`, `cyclones.py`, `outdoors.py`, `air.py`, `snow.py`, `events.py`, `forecast.py`, `models.py`, `utils.py` |
| `wam-rules` | alert rules, derived alerts, translation of app-written alert text | `forecast_analysis.py`, `rules.py`, `health.py`, `alert_text.py`, `alert_lang_*.py`, `i18n.py`, `i18n_extra.py` |
| `wam-store` | settings, cache, history, diary, diagnostics, crash log | `config.py`, `cache.py`, `history.py`, `diary.py`, `diagnostics.py`, `crash.py`, `state.py` |
| `wam-windows` | toasts, tray icon, autostart, single instance, sound, voice, hotkey | `toasts.py`, `tray.py`, `autostart.py`, `commands.py`, `sounds.py`, `voice.py` |
| `wam-app` | windows, pages and widgets | `app.py`, `mini.py`, `phoneview.py`, `ui/*.py` |

Use `windows` (windows-rs) for Win32 and WinRT, `egui`/`eframe` or `tauri` for
the window layer, `reqwest` + `serde` for feeds, `rusqlite` or JSON files for
storage. Choose the UI toolkit in milestone 0 and do not mix two.

## Milestones

0. **Toolchain.** Install rustup and the MSVC build tools, add a `rust` job to
   CI with `cargo fmt --check`, `cargo clippy -D warnings` and `cargo test`.
   Pick the UI toolkit with a one-window spike (tray icon, toast click, DPI
   scaling).
1. **`wam-store` + `wam-core`.** Port pure logic first: units, geocoding,
   weather fetch and cache. Port the existing Python checks as Rust tests
   against saved JSON samples (no network).
2. **`wam-rules`.** Port alert generation, the 343-key alert catalog and the
   842-key UI table. Keep the same keys so `tools/check_alert_lang.py` and the
   translation checks stay the guardrail.
3. **`wam-windows`.** Native toasts, tray menu, single instance, crash log and
   restart. Verify with the existing quiet test toast and a fatal-error test.
4. **`wam-app`.** Rebuild the pages in the chosen toolkit, starting with
   Dashboard, then Alerts, Settings, wizard, Radar, Outdoors and the rest.
5. **Parity and release.** Run both apps against the same live feeds for one
   release cycle, compare alert counts and notifications, then switch
   `build.ps1`, the release workflow and the README to the Rust binary.

Each milestone ships nothing until it passes the Python checks it replaces.
Keep the Python release line alive until milestone 5 completes.
