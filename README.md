<p align="center"><img src="assets/logo.png" width="96" alt="Weather Alert Monitor icon"></p>

# Weather Alert Monitor

A free Windows desktop app that watches the weather for the places you choose and
sends Windows notifications when dangerous conditions are coming.

No account. No API key. No payment. No tracking.

[**Download the latest release**](https://github.com/MeltdownCore/weather-alert-monitor/releases/latest)

## Watch the trailer

[![Watch the Weather Alert Monitor trailer on YouTube](https://i.ytimg.com/vi/ok2LnOS86Jk/maxresdefault.jpg)](https://youtu.be/ok2LnOS86Jk)

[Watch the trailer on YouTube](https://youtu.be/ok2LnOS86Jk)

![Dashboard](docs/screenshots/dashboard.png)

## What is new

**1.5.5:** the first-run setup wizard, Settings, Dashboard, Radar, map picker, Changelog and the remaining Outdoors labels now follow your language; a fatal error writes `logs\crash.log` and the app starts again; new free warning feeds for Hong Kong (HKO) and Brazil (INMET), with Outdoors coverage notes outside their area; native Windows toasts through the Windows Runtime API; and all extra interface strings are merged into one table.

**1.5.4:** the blue background behind the weather art in the mini window is gone, and the art draws directly on the card with deeper colours on light themes.

**1.5.3:** lightning now starts behind the cloud and ends below the cloud base, and thunderstorm with hail weather shows rain, ice stones and lightning under the cloud; and the mini window is larger, with animated weather art, high and low, rain start note, alert count, top alert strip, click actions and a right-click menu.

**1.5.2:** rain and snow in the weather illustration now fall under the cloud and behind it; the build turns off UPX compression and hidden, encoded PowerShell calls to remove common triggers for a Windows Defender false positive (`Trojan:Win32/Bearfoos.A!ml`); and the README has steps for antivirus warnings.

**1.5.1:** the Dashboard hero card grows to fit every line, so the place, temperature, snow note and yesterday line no longer overlap or get cut off; the weather illustration now keeps animating after each refresh; and Fahrenheit temperature differences no longer add 32°F.

**1.5.0:** a new **Outdoors** page with snow, river, tide, cyclone, wildfire smoke, garden, solar and indoor comfort cards; snow reports plus snow, ice, blizzard, snow squall and blowing snow alerts; repeat reminders for severe and extreme alerts until acknowledged; warning update, cancel and all-clear recap notices; a map pin place picker; MET Norway as a backup weather source; thunderstorm asthma alerts; a hazard timeline legend table on the Dashboard that explains the color levels and limits in each row; and new notification switches in Settings.

**1.4 and 1.3:**

**1.4.2:** the release build leaves out extra runtime files. The GitHub release exe is about 630 KB smaller than 1.4.0.

**1.4.0:** forecast-change alerts; event weather watch with a Plans page; a lightning proximity tracker; an All places watch board; a forecast report card; a storm evidence log with HTML reports; a 48-hour hazard timeline; a local read-only phone view with QR code; home weather station input; a local automation webhook trigger; allergen-only pollen alerts; a color-blind radar palette; storm preparation checklists; and space weather and aurora alerts from NOAA SWPC.

**1.3.4:** official MeteoAlarm warnings for 38 European countries and Bureau of Meteorology warnings for Australia; measured station values in the weather diary from Meteostat; a local diagnostics log with **Copy diagnostics**; the trailer link in the app; Portuguese, Italian, Dutch and Polish; the developer copy; and automated GitHub releases from version tags.

**1.3.3:** Start with Windows now runs the app with administrator permissions after sign-in. Windows asks for approval once when you turn the switch on.

**1.3.2:** toast buttons and toast links now bring the app back from the tray and open the right page.

**1.3.1:** closing the window now asks whether to send the app to the system tray or close it. In the tray the app keeps checking for alerts. Open the window again from the tray icon or by starting the app again.

**1.3.0:** fail-safe notifications with retries, grouped toasts, a repeat cooldown and an alert sound level; official DWD warnings for Germany; sleep and restart catch-up with missed and delayed alerts; SHA-256 checked update downloads (integrity only, the exe is still unsigned); clear missing-data states for air quality; reduced motion and keyboard focus for controls; and smoke-test and automated checks.

**1.2.5:** custom alert rules, radar warning areas, forecast confidence, past-years comparison, an air chart and pollen outlook, a best outdoor window, notification reasons, voice alerts, a weather diary, seasonal mute, and travel mode.

**1.2.4:** the update section can download and install a new version, then start it again with your settings.

**1.2.3:** the forecast week starts today, not yesterday.

**1.2.2:** the app icon now appears on the app windows and the taskbar, and the exe is 13 MB instead of 18.7 MB.

**1.2.1:** places load in parallel, the 8-place limit is enforced, and more labels follow the selected language.

- **Tray icon** with quick actions, and an improved **mini window** that stays on top with an animated weather art, high and low, rain note, top alert strip and right-click menu.
- **Alert types you control.** Switch notifications on or off for 17 alert types.
- **Keyboard shortcuts**, a **manual tone picker**, and **quiet hours**.
- **Watch up to 8 places** at the same time.
- **Health page:** air quality, pollen, UV, visibility, dew point, sea and surf.
- **Rain start nowcast** and a **warmer/colder than yesterday** line.
- **Official US SPC outlooks** and **Environment Canada alerts**.
- **Toast buttons:** Open radar and Snooze 1 hour.
- **Daily briefing**, recent alert history, and settings export/import.
- **Update check**, text sizes from 100% to 150%, a high-contrast theme, and
  English, Spanish, German, French, Portuguese, Italian, Dutch and Polish.

## Features

### Alerts

- Official US National Weather Service warnings.
- Official German DWD warnings for places in Germany.
- Official MeteoAlarm warnings for 38 European countries (Germany uses DWD).
- Official Australian Bureau of Meteorology warnings for the state or territory
  of the place (state-wide feeds).
- Official Hong Kong Observatory warnings for Hong Kong, and INMET warnings for
  Brazil (matched by the warning polygon around the place).
- NOAA Storm Prediction Center Day 1 outlooks for severe storms.
- Environment and Climate Change Canada alerts.
- Worldwide cyclones, floods, wildfires and tsunamis from GDACS.
- Retry of failed toasts, grouped toasts for up to 3 new alerts, and a repeat
  cooldown for small alerts (severe and extreme alerts skip the cooldown).
- Missed alerts from a sleep or restart, and a "Delayed" label for alerts that
  arrive after the PC wakes up.
- Local analysis of the forecast for tornado-class storms, flash floods, high
  wind, extreme heat, extreme cold, heavy snow, ice, fog, rain, dust and UV.
- Every alert shows its place, source and severity.
- Per-type switches, a minimum severity, and filters for official or forecast alerts.
- Quiet hours with an option to let extreme alerts through.
- Snooze all alerts for one hour from the tray or from a toast.
- Your own wind, rain, heat, cold and pressure rules.
- A seasonal mute for one alert type, with an optional end date.
- Travel mode for another saved place, with automatic return.
- A notification log that says why each alert did or did not send a popup.
- Forecast-change alerts when the saved daily forecast changes.
- Event weather watch and alerts up to 48 hours before an event (Plans page).
- Lightning proximity tracker and nearby-strike alerts (Americas and Atlantic).
- Space weather and aurora alerts from NOAA SWPC.
- Storm preparation checklists and a storm evidence log with HTML report export.
- Local automation webhook triggers for new alerts.
- Snow alerts for heavy snow, light snow, blizzards, snow squalls, blowing snow,
  freezing rain and black ice, plus a snow report even when another alert is active.
- Repeat reminders for severe and extreme alerts until you acknowledge them.
- Warning update and cancel notices, and an all-clear storm recap when an alert ends.
- River flood, high tide, tropical cyclone, wildfire smoke, garden soil, low solar
  output and thunderstorm asthma alerts.
- MET Norway as a backup weather source when Open-Meteo is not available.

### Weather

- Current conditions: temperature, feels-like, humidity, dew point, wind, gusts,
  pressure, cloud cover, UV and visibility.
- Animated rain radar with the last two hours of RainViewer frames, a 30-minute
  nowcast and NASA GIBS map tiles. Pan, zoom and play.
- 7-day forecast and a 24-hour chart with rain probability, wind and UV.
- Rain start nowcast: "Rain now" or "Rain in 15 min".
- A comparison with the same hour yesterday.
- Up to 8 saved places, with one active place at a time.
- Forecast confidence, with a per-day temperature and rain spread.
- A comparison with the 2016–2025 average for the week.
- A dry daylight window for the next 12 hours.
- Warning polygons and disaster circles on the radar.
- Color-blind radar color palette option.
- 48-hour hazard timeline on the Dashboard.
- Forecast report card with forecast error and rain timing.
- All places watch board with a card for every saved place.
- Home weather station readings and a read-only phone view with QR code.
- New **Outdoors** page: snow report, river level, tide and coastal flood, tropical
  cyclone tracker, wildfire smoke, garden and soil, solar output forecast and an
  indoor comfort and window guide.
- Map pin place picker in Settings and the welcome window.

### Health

- Air quality: European AQI, US AQI, PM2.5, PM10 and ozone.
- Pollen: grass, birch, alder, olive, ragweed and mugwort where the data exists
  (Europe), with switches to show and alert only your allergens.
- Lightning proximity tracker with nearby counts and safe timer (Americas and Atlantic).
- Space weather: Kp index, G scale, local aurora chance and SWPC alerts.
- 24-hour air quality chart and a 3-day pollen outlook.
- UV index with a short advice line.
- Visibility and dew point.
- Sea and surf near the coast: wave height, wave period, wave direction and sea
  surface temperature.
- Thunderstorm asthma risk note on the Health page when storms and pollen overlap.
- Indoor temperature, humidity, condensation risk and window advice when a home
  station reports indoor readings.

### Windows

- Tray icon with Open, Refresh, Mini window, Pause, Snooze, Settings and Quit.
- Close to the tray: the window close button asks whether to send the app to
  the system tray or close it. Alerts keep arriving in the tray.
- Mini window with an animated weather art, temperature, condition, place,
  high and low, rain start note, alert count and the top alert in a colored
  strip. Click the alert strip to open Alerts, double-click to open the main
  window, and right-click for the menu. Drag it anywhere; the position is saved.
- Toast notifications with action buttons where Windows supports them. An
  alert is marked sent only after Windows accepts the toast. Toasts use the
  native Windows Runtime (winrt) API; PowerShell is only a fallback.
- Crash logging to the diagnostics log and a limited automatic restart after a
  fatal error (up to 3 restarts in 10 minutes, then the app stays closed).
- A sound level choice: all alerts, severe and extreme (default), or extreme only.
- Daily briefing at a time you choose.
- Recent alert history and a notification log.
- Voice alerts with a voice and speed choice.
- A weather diary with all-time records, measured station values after each day
  ends, and CSV export.
- A local diagnostics log, and **Copy diagnostics** in Settings → About.
- Start with Windows through Task Scheduler with administrator permissions
  (highest privileges), so it opens with your other administrator apps. It
  restarts after a failure and does not wake the PC. Windows asks for approval
  once when you turn the switch on; it needs an administrator account.
- Text sizes of 100%, 125% and 150%.
- High-contrast theme, reduced motion, and keyboard focus on buttons, toggles,
  segmented controls, theme tiles and navigation items.

### Look and feel

Eight themes: Graphite, Slate, Ocean, Ember, Violet, Terminal, Paper and High
contrast. You can also build a custom theme with your own colours and corners.

## Screenshots

| Radar | Forecast |
| --- | --- |
| ![Radar](docs/screenshots/radar.png) | ![Forecast](docs/screenshots/forecast.png) |

| Health | Alerts |
| --- | --- |
| ![Health](docs/screenshots/health.png) | ![Alerts](docs/screenshots/alerts.png) |

| Notification settings | Alert sounds |
| --- | --- |
| ![Notification settings](docs/screenshots/settings-notifications.png) | ![Alert sounds](docs/screenshots/settings-sounds.png) |

| Tone picker | Mini window |
| --- | --- |
| ![Tone picker](docs/screenshots/tone-picker.png) | ![Mini window](docs/screenshots/mini-window.png) |

| What's new | Data and privacy |
| --- | --- |
| ![What's new with the trailer link](docs/screenshots/whats-new.png) | ![Data and privacy with Copy diagnostics](docs/screenshots/settings-about.png) |

| Portuguese | Italian |
| --- | --- |
| ![Settings in Portuguese](docs/screenshots/language-portuguese.png) | ![Settings in Italian](docs/screenshots/language-italian.png) |

| Dutch | Polish |
| --- | --- |
| ![Settings in Dutch](docs/screenshots/language-dutch.png) | ![Settings in Polish](docs/screenshots/language-polish.png) |

More images are in [docs/screenshots](docs/screenshots).

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl+1 ... Ctrl+7 | Dashboard, Radar, Forecast, Health, Alerts, Settings, What's new |
| Ctrl+F | Search for a place |
| Ctrl+M | Show or hide the mini window |
| Ctrl+R or F5 | Refresh now |
| Space | Play or pause the radar |
| Esc | Close the current toast |

## Tray and mini window

The tray icon stays in the notification area while the app runs. Right-click it
for Open, Refresh, Mini window, Pause, Snooze, Settings and Quit. The tooltip
shows the current temperature and the number of alerts.

When you close the window, the app asks what to do. **Send to tray** hides the
window and keeps the app checking the weather and sending alerts. **Close app**
quits the app. **Cancel** or Esc keeps the window open. The mini window hides
with the main window and returns when the window is restored.

Double-click the tray icon, choose **Open**, or start the app again to show the
window from the tray. **Quit** in the tray menu closes the app without asking.

![Close dialog](docs/screenshots/close-dialog.png)

Press **Ctrl+M**, use the tray menu, or turn on **Show the mini window** in
Settings. The mini window stays above other windows. It shows an animated
weather art for the current conditions, the high and low, the rain start note,
the alert count and the top active alert in a colored strip. Click the alert
strip or the alert count to open the Alerts page, double-click the card to open
the main window, and right-click for Open, Refresh now, Alerts and Close. Drag
it to move it; the position is saved.

## Start with Windows

Turn on **Settings → Windows and app → Start with Windows**. Windows asks for
administrator approval once. After that, Windows starts Weather Alert Monitor
with administrator permissions when you sign in, together with your other
administrator apps. It does not ask again at each sign-in. The task restarts
the app after a failure and does not wake the PC. An administrator account is
needed.

If Start with Windows was already on in a version before 1.3.3, the entry
starts without administrator permissions. Turn the switch off and on again and
approve the Windows prompt to update it.

Turn the switch off to remove the start task and any older start entry.

## Your alert sounds

1. Open **Settings → Alert sounds**.
2. Choose your own `.mp3` or `.wav` file for Tornado Warning, Severe Thunderstorm
   Warning, Flash Flood Warning or Tsunami Warning. Your file always wins over a
   built-in tone.
3. Press **Choose tone...** to pick one of the 18 emergency patterns for all
   other alerts, or leave it on **Auto** to use the country tone of the place you
   watch.
4. Press **Test** to hear the result.

Supported formats: `.mp3` and `.wav`. Windows must be able to decode the file;
the app tells you if it cannot. If a sound does not start, try a standard
44.1 kHz MP3.

## Languages and accessibility

The interface is available in English, Spanish, German, French, Portuguese,
Italian, Dutch and Polish. Choose the language in Settings → Appearance.
Translated text includes the first-run setup wizard, Settings, Dashboard,
Radar, map picker, Outdoors, Changelog, the phone page, weather condition
names, toast buttons, notices and daily briefings, and the app's own alert text
(forecast, health, rules, forecast changes, events and Outdoors alerts).
Official warning text stays in the provider's language. The safety checklists
on the Alerts page, and level words and a few labels on the Health page, are
still English.

Settings → Data and privacy has text sizes of 100%, 125% and 150%. The High
contrast theme is in the theme list. Settings → Appearance has a **Motion**
switch: **Reduced** turns off page slides, overlay slides and radar autoplay.

Use **Tab** to move through buttons, toggles, segmented controls, theme tiles
and the side navigation. Press **Return** or **Space** to use the focused
control. Segmented controls also accept the Left and Right arrow keys.

## Data sources (all free)

| Data | Source | Cost |
| --- | --- | --- |
| Forecast, current weather, rain nowcast, geocoding | [Open-Meteo](https://open-meteo.com) | Free, no key |
| Air quality and pollen | [Open-Meteo Air Quality](https://open-meteo.com/en/docs/air-quality-api) | Free, no key |
| Waves and sea temperature | [Open-Meteo Marine](https://open-meteo.com/en/docs/marine-weather-api) | Free, no key |
| Radar frames | [RainViewer](https://www.rainviewer.com/api.html) | Free, no key |
| Base map tiles | [NASA GIBS](https://www.earthdata.nasa.gov/eosdis/science-system-description/eosdis-components/gibs) | Public domain |
| US warnings | [NWS / weather.gov](https://www.weather.gov/documentation/services-web-api) | Free, no key |
| US severe-storm outlooks | [NOAA Storm Prediction Center](https://www.spc.noaa.gov/products/outlook/) | Public domain |
| Canada alerts | [Environment and Climate Change Canada](https://api.weather.gc.ca/) | Free, no key |
| Germany warnings | [Deutscher Wetterdienst (DWD) WFS](https://maps.dwd.de/geoserver/dwd/ows) | Public domain, no key |
| Europe warnings (38 countries) | [MeteoAlarm](https://meteoalarm.org) public Atom feeds and region geocodes | Free, no key |
| Australia warnings | [Bureau of Meteorology](https://www.bom.gov.au/) state RSS feeds | Free, no key |
| Hong Kong warnings | [Hong Kong Observatory Open Data](https://data.gov.hk/en-data/dataset/hk-hko-rss-weather-warning-information) | Free, no key, credit HKO |
| Brazil warnings | [INMET](https://portal.inmet.gov.br/avisos) | Free, no key |
| Diary station data | [Meteostat](https://meteostat.net/) | CC BY 4.0, no key |
| Global disasters | [GDACS](https://www.gdacs.org/) | Free, no key |
| Automatic location | [ipapi.co](https://ipapi.co/) | Free tier |

## Install

Download `WeatherAlertMonitor.exe` from the latest release and run it. The file
includes Python and all libraries; there is no installer. On the first start,
the setup wizard asks for your place, units, sounds and notifications.

Windows 10 or Windows 11 (64-bit) is required. The app is unsigned, so Windows
SmartScreen may show a warning. Choose **More info → Run anyway** if you trust
the download. If Windows Defender flags the file, see
[Antivirus warnings](#antivirus-warnings). See also [Code signing](#code-signing).

## Run from source

```bash
python -m pip install pillow winrt-runtime winrt-Windows.UI.Notifications winrt-Windows.Data.Xml.Dom winrt-Windows.Foundation winrt-Windows.Foundation.Collections
python main.py
```

Python 3.10 or newer. Tkinter ships with the standard Windows Python installer.
The `winrt-*` packages are optional; without them the app sends toasts through
PowerShell.

## Build the .exe

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

or manually:

```bash
python -m pip install pyinstaller pillow winrt-runtime winrt-Windows.UI.Notifications winrt-Windows.Data.Xml.Dom winrt-Windows.Foundation winrt-Windows.Foundation.Collections
python tools/make_icon.py
python -m PyInstaller --noconfirm --clean WeatherAlertMonitor.spec
```

The result is `dist/WeatherAlertMonitor.exe` (single file, no console window) and
`dist/SHA256SUMS.txt` with its SHA-256 hash. Attach both files to a release; the
in-app updater needs both. The build trims unused Tcl/Tk data and Pillow plugins.
It turns UPX compression off on purpose, because packed executables are more
likely to get antivirus false positives. To sign the exe with a certificate,
see [Code signing](#code-signing).

Pushing a version tag such as `v1.5.2` starts
`.github/workflows/release.yml`. The workflow checks that the tag matches
`config.VERSION` and `build/version_info.txt`, runs the offline checks, builds
the exe, `SHA256SUMS.txt` and a screenshots zip, checks the exe version and
checksum, and publishes a GitHub release with notes from `CHANGELOG.md`, the
trailer link, `LICENCE.txt` and the screenshots zip.

`docs/social-preview.png` is a 1280 × 640 preview image for the repository.
Upload it in GitHub under **Settings → Social preview**.

Manual desktop checks are in [docs/SMOKE_TEST.md](docs/SMOKE_TEST.md). Automated
checks run in `.github/workflows/checks.yml`: compile, offline feature checks,
administrator start checks, delivery checks, the follow-up checks (MeteoAlarm,
BOM, station data, diagnostics, languages and the release workflow), the
developer-copy checks, the alert text catalog checks
(`tools/check_alert_lang.py`), `tools/check_next.py` (translations, alert text,
crash recovery, new feeds, Outdoors coverage and native toasts) and the earlier
regression checks.

## Where settings are stored

`%LOCALAPPDATA%\WeatherAlertMonitor\`

- `settings.json` – places, units, refresh time, notification choices, sounds
- `cache\` – weather cache and map tiles
- `sounds\` – built-in tones and copies of your alert sounds
- `logs\diagnostics.log` – local log of errors and refresh results (JSON lines, rotated at 200 KB)
- `logs\crash.log` – full traceback of each error (rotated at 200 KB)
- `weather_diary.json` – one row per day for the weather diary
- `notification_log.json` – the latest notification reason for each alert
- `alert_state.json` – the last check time and active alerts, for sleep and restart catch-up
- `crash_restarts.json` – times of automatic restarts after a crash (limit 3 per 10 minutes)
- `cache\air.json` – the last good air quality reading (kept up to 24 hours when a fresh reading is not available)

Use **Settings → About** to export your settings, import them on another PC,
reset the app, or press **Copy diagnostics**. The diagnostics report has the
app version, feed status and recent log lines. It has no place names or
coordinates, and the app does not upload it.

## Notes and limits

- Radar coverage depends on the radar network near you. Outside radar coverage
  the map still works.
- Official government alerts are used where a free feed exists (US NWS, US SPC,
  Canada ECCC, Germany DWD, MeteoAlarm for 38 European countries, Australia BOM,
  Hong Kong Observatory, INMET for Brazil, GDACS). Everywhere else the app
  derives warnings from the forecast and marks them as **Forecast analysis**.
  The alerts page says which official service covers the current country.
- Hong Kong Observatory warnings cover Hong Kong only and keep the English text
  of the warningInfo feed. INMET warnings cover Brazil and are matched by the
  warning polygon around the place; their text stays in Portuguese.
- Outdoors river gauges and tide stations use NOAA services and cover the United
  States only. The cyclone tracker uses NOAA NHC and covers the Atlantic and the
  eastern and central Pacific only. Outside these areas the Outdoors cards show
  that the card is not available for the place.
- MeteoAlarm warnings come from the public MeteoAlarm Atom feeds. The app
  downloads the public region file once per country and keeps it for 30 days.
  A warning is shown when its region code contains the place. Area text stays in
  the provider's language.
- Bureau of Meteorology warnings cover the state or territory of the place, not
  a smaller area. The BOM RSS feeds have no severity field, so the app estimates
  the level from the warning title.
- The weather diary stores forecast values during the day. After the day ends,
  the app replaces them with measured daily values from the nearest Meteostat
  station within 250 km. Station data can be missing or arrive one or two days
  late; if no station data exists, the forecast values stay and are marked as
  forecast. Meteostat data is CC BY 4.0.
- A tornado cannot be detected from a forecast. Tornado warnings come from the
  official NWS feed and use your tornado sound when one is active.
- Pollen data is only available in Europe. Marine data is only available near
  the coast.
- If the connection drops, the app retries every minute and keeps the last
  report on screen.
- Voice alerts use the voices installed in Windows. The default voice works on
  every Windows 10 and 11 PC.
- The app checks GitHub for a new release about once a day. You can turn this off
  in Settings. When a newer release exists, Settings shows **Download and
  install**. The app downloads the exe and the release `SHA256SUMS.txt` file,
  checks the file size, Windows version and SHA-256, closes, replaces the old
  file and starts the new version. Your settings stay. If the release has no
  checksum file or the checksum does not match, the update does not install.
- A long sleep or a restart can delay a check. The app refreshes at once after
  a gap of more than 90 seconds, marks new alerts as delayed, and lists alerts
  that ended while the app was not running under "While you were away".
- Air quality data can be missing for a short time. The app shows "No data" or
  the last good reading with its age. A stale reading never creates a health alert.
- The update checksum protects against a changed download. It does not replace a
  code-signing certificate.

## Antivirus warnings

Windows Defender can flag the unsigned exe as `Trojan:Win32/Bearfoos.A!ml`.
The `!ml` suffix means a machine-learning guess, not a match on known malware.
Defender also says "This program is dangerous and executes commands from an
attacker." If the SHA-256 of the file matches `SHA256SUMS.txt` from the
release, it is the official build and the alert is a false positive. Version
1.5.2 turns off UPX compression and removes hidden, encoded PowerShell calls
because these raise that score.

If Defender removes the file:

1. Compare the file SHA-256 with `SHA256SUMS.txt` from the release. If
   Defender quarantined the file and you need it for the report below, open
   **Windows Security → Virus & threat protection → Protection history**, open
   the item, choose **Actions → Restore**, and check the hash before you run
   it. You can also use a fresh build from source instead.
2. Submit the exe at [Microsoft Security Intelligence](https://www.microsoft.com/en-us/wdsi/filesubmission)
   as a software developer, say that you believe it is not malware, and add
   the detection name and app version in the notes.
3. After Microsoft reviews the file, install the clean copy. Open
   **Settings → Windows and app → Start with Windows** and turn it on again if
   Defender removed the old start task.
4. Do not turn off real-time protection.

## Code signing

The exe is not signed. A code-signing certificate proves who made the file, and
Windows SmartScreen uses it to reduce warnings. A certificate is not part of this
repository. The updater verifies the published SHA-256 hash of the download, so a
changed or incomplete file is rejected before install.

To sign a build on a PC that has a certificate:

```powershell
powershell -ExecutionPolicy Bypass -File tools/sign_exe.ps1 `
  -Exe dist\WeatherAlertMonitor.exe -PfxPath C:\path\certificate.pfx
```

The script asks for the certificate password, adds a timestamp and checks the
signature. You can also pass `-Thumbprint` for a certificate in the Windows
certificate store.

For a free option, open-source projects can apply to
[SignPath Foundation](https://signpath.org/apply). SignPath requires an
OSI-approved license and reviews each application and each release. This
repository has no OSI-approved license file yet.

## License

Weather Alert Monitor is licensed under the
[Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International License](LICENCE.txt).

- **Personal use is free.** Use it yourself, at home or at work.
- **No commercial use.** You may not sell the app or make money from it.
- **No changed versions.** You may not share a modified copy.
- **Credit the author.** Keep the name MeltdownCore with any copy you share.

This is not an open-source license. The source code is public so people can
check it and build it for their own use, not to publish changed versions.

Weather data belongs to the providers listed above and keeps their terms.
Python, Pillow and other bundled libraries keep their own licenses.

Source code: [github.com/MeltdownCore/weather-alert-monitor](https://github.com/MeltdownCore/weather-alert-monitor)
