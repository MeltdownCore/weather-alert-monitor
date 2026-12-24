# Changelog

All notable changes to Weather Alert Monitor are listed here.
The format follows Keep a Changelog, and the version numbers follow Semantic Versioning.

## 1.5.5 - 2026-12-24

### Added
- **Translations for the setup wizard and main pages.** The first-run setup wizard, Settings, Dashboard, Radar, map picker, Changelog and the remaining Outdoors labels now follow the selected language in all 8 languages. Theme names, tone names, automation URL checks, sound file errors, weather condition names, toast buttons, notices, daily briefings and the phone page are translated too. Official warning text stays in the provider's language.
- **Crash log and self-restart.** A fatal error now writes the full traceback to `logs\crash.log`. The app starts again after a fatal error, up to 3 times in 10 minutes.
- **Official warnings for Hong Kong and Brazil.** New free feeds: Hong Kong Observatory and INMET (Brazil). Outdoors river, tide and cyclone cards show a coverage note outside their area instead of a misleading empty state.
- **Native Windows toast notifications.** Toasts use the Windows Runtime notification API when the `winrt` packages are installed, and PowerShell stays as the fallback.

### Changed
- **String tables merged.** All interface strings added after the core table now live in one file, `weather_monitor/i18n_extra.py` (842 keys for each of the 8 languages). The temporary `i18n_late*` and `i18n_new_*` modules are removed.
- The version is now 1.5.5.

### Notes
- Some labels are still English: the safety checklists on the Alerts page, and level words and a few labels on the Health page.

## 1.5.4 - 2026-12-24

### Changed
- **Mini window art background.** The blue panel behind the weather art in the mini window is gone. The art now draws directly on the card, with deeper colours on light themes so clouds, snow, the moon and the sun stay visible.
- The version is now 1.5.4.

## 1.5.3 - 2026-12-24

### Fixed
- **Lightning in the weather illustration.** Lightning now starts behind the cloud and ends below the cloud base. Before, the bolt showed above the cloud. Thunderstorm with hail weather codes now show a hailstorm scene with rain, ice stones and lightning, and all of it comes from under the cloud and behind it.

### Changed
- **Mini window.** The mini window is larger and easier to read. It shows animated weather art for the current conditions, the high and low, the rain start note, an alert count and the top alert in a colored strip. Click the alert strip to open the Alerts page, double-click the card to open the main window, and right-click for a menu with Open, Refresh now, Alerts and Close. It still remembers its position.
- The version is now 1.5.3.

## 1.5.2 - 2026-12-24

### Fixed
- **Rain and snow in the weather illustration.** Rain and snow now fall from under the cloud and behind it. Before, drops showed above and in front of the cloud. The Dashboard keeps the "Updated" line above the illustration.
- **Windows Defender false positive.** Defender flagged the unsigned PyInstaller build as `Trojan:Win32/Bearfoos.A!ml`, a machine-learning guess, and removed it with its start task. The build no longer compresses bundled libraries with UPX, and toast notifications and voice alerts no longer start PowerShell with a hidden window, an execution-policy bypass or an encoded command. Both are common triggers for heuristic detections. Toast notifications still pass the script as plain PowerShell command text, so other languages and quotes work.

### Changed
- The version is now 1.5.2.

### Notes
- The exe is still unsigned. Code signing remains the permanent fix for SmartScreen and antivirus warnings. If Defender still flags the new release, check the SHA-256 and submit the exe to Microsoft as a false positive. The README has the steps. After you install the clean copy, turn **Settings → Windows and app → Start with Windows** on again if Defender removed the old start task.

## 1.5.1 - 2026-12-24

### Fixed
- **Dashboard hero card layout.** The place name, current temperature, condition and extra snow and yesterday lines no longer overlap or get cut off at the bottom of the card. Larger text sizes now grow the card to fit every line.
- **Weather illustration animation.** The weather illustration now keeps moving after each data refresh. Clouds drift and bob with wind streaks behind them, rain and snow fall with smooth frame timing, fog drifts across, sun rays turn slowly, and stars twinkle under a bobbing moon.
- **Temperature differences in Fahrenheit.** The warmer or colder line under the hero and the feels-like card now scale the difference correctly instead of adding 32°F.

### Changed
- The version is now 1.5.1.

## 1.5.0 - 2026-12-24

### Added
- **Outdoors page.** A new page with cards for the snow report, river level watch, tide and coastal flood watch, tropical cyclone tracker, wildfire smoke watch, garden and soil watch, solar output forecast, and indoor comfort and window guide.
- **Full snow alerts and reports.** Snow alerts for heavy snow, light snow, blizzards, snow squalls, blowing snow, freezing rain and black ice, with a snow report and snowfall totals on the Dashboard, Forecast and phone view. Snow reporting works during alerts in other categories and uses estimated snowfall during MET Norway backup weather.
- **Alert acknowledgement and repeat reminders.** Severe and extreme alerts repeat until acknowledged from the toast or Alerts page, with a repeat interval and limit in Settings.
- **Warning update and cancel notices, and all-clear recap.** Notices when an official warning changes or ends, and a storm recap with duration, peak gust and peak rain when it is over.
- **More alerts.** River flood and rapid river rise, high tide above MHHW, nearby tropical cyclones, wildfire smoke, dry or frosty garden soil, low solar output and thunderstorm asthma.
- **Map pin place picker.** Pick a place on a small map in Settings or the welcome window.
- **MET Norway backup weather.** Weather falls back to the MET Norway compact forecast when Open-Meteo fails.
- **New alert types and notification switches.** Settings add switches for repeat reminders, warning updates and all-clear notices, and new Outdoors settings.
- **Hazard timeline legend.** The Dashboard timeline now has a small table that explains the color levels and limits for each row.

### Changed
- The version is now 1.5.0.

## 1.4.2 - 2026-12-20

### Changed
- The release build uses Python 3.12 and leaves out `ucrtbase.dll`, which is included in Windows 10 and 11. The GitHub release exe is about 1.1 MB smaller than 1.4.1 and about 630 KB smaller than 1.4.0.
- The version is now 1.4.2.

## 1.4.1 - 2026-12-20

### Changed
- The release build moved to Python 3.13. This published build was larger than 1.4.0 because the CI Python package still added `ucrtbase.dll` and larger OpenSSL files. Version 1.4.2 corrects this.
- Translation data is stored in a compact form, a small command-line parser replaces `argparse`, and unused Python modules and Tcl/Tk files are left out.
- The version is now 1.4.1.

## 1.4.0 - 2026-12-20

### Added
- **Forecast-change alerts.** The app saves the first forecast each day and sends an alert when the high or low temperature, rain chance, rain amount or wind gust changes by a set limit.
- **Event weather watch.** A new **Plans** page stores events (name, place, date and start/end time) and shows a good, watch or poor rating for the event window. Watch and poor events in the next 48 hours create alerts.
- **Lightning proximity tracker.** The Health page shows nearby strikes, distance and direction from the last 60 minutes, counts within 10, 25 and 50 km, and a 30-minute safe timer. Strikes from the last 30 minutes create lightning alerts. Data comes from the public GOES-19 GLM feed via WxAlerts.org and covers the Americas and the Atlantic.
- **All places watch board.** A new **All places** page shows a card for every saved place with current conditions, the top active alert and quick buttons to switch, travel or add places.
- **Forecast report card.** The Forecast page compares saved first forecasts with verified diary values: high and low temperature error, rain error, gust error and how often rain timing was correct.
- **Storm evidence log.** Every alert has **Log evidence** to save a note and up to six photos. Saved evidence entries can be exported as a self-contained HTML report with photos and diary values, or deleted.
- **48-hour hazard timeline.** The Dashboard shows a compact timeline for rain, wind, temperature, UV, air quality and pollen, with the current hour marked.
- **Local phone view.** Settings can start a read-only weather page on the local network with a private link token, a QR code and a copy-link button.
- **Home weather station input.** Settings can read a local station feed (Ecowitt, Tempest or generic JSON from a URL or file). The Dashboard shows live values and custom alert rules use fresh station values first.
- **Local automation trigger.** Settings can send a JSON POST to a local webhook URL when a new alert arrives, with a minimum severity choice and a test button.
- **My allergens only.** Health page pollen rows have switches. Unselected pollen types are dimmed and do not create pollen alerts.
- **Color-blind radar colors.** A new setting swaps the radar palette and legend for a blue, yellow, orange and pink scale.
- **Storm preparation checklist.** Severe and extreme alerts show a per-category checklist. Ticks are saved for the alert.
- **Space weather and aurora alerts.** The Health page shows the planetary Kp index, G scale, local aurora chance and recent NOAA SWPC alerts. Geomagnetic storms, aurora and recent SWPC advisories create space weather alerts.

### Changed
- The alert type list now includes forecast change, event weather, lightning and space weather.
- The weather diary CSV export adds forecast baseline columns for the report card.
- The Settings page has three new sections: Home weather station, Local automation and Phone view.
- Keyboard shortcuts: Ctrl+8 opens All places and Ctrl+9 opens Plans.
- The version is now 1.4.0.

## 1.3.4 - 2026-12-19

### Added
- **Official MeteoAlarm warnings for 38 European countries.** Places in these countries now get official MeteoAlarm warnings from the public Atom feeds. Region polygons and other region code aliases are matched to the place coordinates. Germany keeps the DWD feed.
- **Official Australian Bureau of Meteorology warnings.** Places in Australia get the state or territory warnings from the public BOM RSS feeds. The feeds are state-wide; the app estimates severity from the warning title because the feeds have no severity field.
- **Measured station values in the weather diary.** After a day ends, the app replaces the forecast values for that day with measured daily values from the nearest Meteostat station within 250 km. The diary entries and CSV export show the source and station name; days without station data stay marked as forecast. Meteostat data is CC BY 4.0.
- **Local diagnostics.** A local log (`logs\diagnostics.log`) records errors, refresh results and feed status. **Settings → About → Copy diagnostics** copies a report with the app version, feed status and recent log lines. The report has no place names or coordinates and is never uploaded.
- **Trailer link in the app.** The What's new page has a **Watch the trailer** link to the YouTube video.
- **Portuguese, Italian, Dutch and Polish interface.** The interface now has eight languages, and the language picker is a menu in Settings → Appearance.
- **More translated labels.** Secondary labels on the alerts page, settings subtitles, place search messages and diary export labels now follow the selected language.
- **Automated releases.** Pushing a `v*` tag starts a GitHub Actions workflow that checks the version and build information, runs the offline checks, builds the exe, `SHA256SUMS.txt` and a screenshots zip, verifies the exe version, checksum and update helper, and creates the GitHub release with notes from `CHANGELOG.md`, the trailer link, the license and the release assets.
- **Developer copy.** `WeatherAlertMonitorDev.exe` and the Director window make it possible to record videos and try scenes without real alerts. See `docs/DEVELOPER_COPY.md`.

### Changed
- The weather diary CSV export has two new columns: `source` and `station`.
- The weather diary record labels no longer say "forecast" when a station record is shown.
- The PyInstaller specs bundle XML and gzip support for the MeteoAlarm, BOM and Meteostat feeds.
- The offline checks workflow runs the new follow-up checks and the developer-copy checks.
- The version is now 1.3.4.

### Fixed
- **The tray refresh tick now schedules its next run before it does work.** This closes a short window where the scheduled job could appear empty during a refresh on a slow machine.
- Weather diary entries that already have station values keep them when a later forecast is recorded for the same day.
- BOM warnings now load with a browser-compatible request agent. Without it, the BOM server returned HTTP 403.
- MeteoAlarm lookup now checks every region polygon that contains the place, so places inside overlapping regions (for example Paris) match the right region code.
- The station picker stays within 250 km and orders stations by distance only, so the nearest station is tried first even when its listed end date is old. If a station file has no row for the date, the app tries the next nearby station.

### Notes
- Code signing and winget are not part of this release.

## 1.3.3 - 2026-12-16

### Changed
- **Start with Windows runs as administrator.** The start switch now creates a Task Scheduler logon task with the highest available privileges. After sign-in, Windows starts Weather Alert Monitor with administrator permissions, together with your other administrator apps. Windows asks for administrator approval once when you turn the switch on; it does not ask at each sign-in. This needs a Windows administrator account; a standard account gets a clear message and no start entry.
- Turning the switch off removes the task and any old Run key entry. New start entries no longer use the Run key fallback.
- Start entries from versions before 1.3.3 run without administrator permissions. Settings shows a note; turn the switch off and on again and approve the Windows prompt to update the entry.
- The version is now 1.3.3.

### Added
- Offline checks for the administrator start task, the one-time approval helper, the Settings messages and the translations.

## 1.3.2 - 2026-12-16

### Fixed
- **Toast buttons and links work again.** A toast button or click starts the app with a `wam://` address. The app now accepts that address from the command line, opens the right page, and brings the window back from the system tray. Before, the app stopped with an argument error.
- Starting the app again with a `wam://` link while it is hidden in the tray now restores the window.
- The close question now closes the app normally when the system tray icon could not be created.
- Pending timers are cancelled on quit, so no callback runs after the window is closed.

### Changed
- The close question lives in `weather_monitor/ui/close_dialog.py` with the other dialogs.
- The version is now 1.3.2.

## 1.3.1 - 2026-12-16

### Added
- **Close to the system tray.** The window close button now asks what to do: **Send to tray** hides the window and keeps the app checking the weather and sending alerts, **Close app** quits completely, and **Cancel** or Esc keeps the window open. In the tray the app keeps watching all places, and the tray icon stays with Open, Refresh, Mini window, Pause, Snooze, Settings and Quit.
- The tray menu **Quit** closes the app at once without the question.
- Starting the app again while it is in the tray brings the window back (fixed for tray restore by toast links in 1.3.2).
- The mini window hides with the main window and returns when the window is opened again.
- The close question is translated into English, Spanish, German and French.

### Changed
- The version is now 1.3.1.

## 1.3.0 - 2026-12-15

### Added
- **Fail-safe notifications.** An alert is marked as sent only after Windows accepts the toast. Failed toasts are retried after 30 seconds and 2 minutes, then held for 15 minutes. The alert stays unread and the notification log shows the Windows error. The in-app banner is shown as a fallback. Up to 3 fresh alerts go out as one grouped toast with a short "What to do" line.
- **Official German warnings (DWD).** Places in Germany now get official DWD warnings through the free public WFS service, with the warning area checked against the place coordinates. The feed registry is ready for more countries.
- **Sleep and restart catch-up.** The app saves its last check and active alerts. After a long sleep or a restart it refreshes at once, marks new alerts as delayed, and lists alerts that ended while the app was not running under "While you were away".
- **Checked update downloads.** The updater now requires the published `SHA256SUMS.txt` release file and checks the SHA-256 of the downloaded exe before it installs it. The build writes `dist/SHA256SUMS.txt`. The exe is still unsigned; see Notes.
- **Alert noise controls.** A repeat cooldown (30 minutes by default) holds small alerts of the same type and place after one was sent. Severe and extreme alerts always pass. Alert sounds have a level: all, severe and extreme (default), or extreme only.
- **Clear missing-data states.** An air quality outage that returns zeros is shown as "No data", or as the last good reading from the cache with its age (up to 24 hours). The air chart no longer draws a flat zero line, and stale air data cannot create a health alert.
- **Reduced motion and keyboard focus.** Settings has a Motion switch. Buttons, toggles, segmented controls, theme tiles, place results and navigation items can be reached with Tab and used with Return or Space.
- **Automated checks and a manual smoke test.** Offline checks for the new features and focused checks for notification delivery, retries, missed alerts and delayed alerts. `docs/SMOKE_TEST.md` lists the checks that need a real Windows desktop.

### Changed
- The exe is smaller: the build drops unused Tcl/Tk encodings, time zone tables, test packages and image format plugins, and compresses the bundled libraries with UPX when it is available. The 1.3.0 exe is about 9.67 MB (9.2 MiB) instead of 13.2 MB (12.6 MiB).
- The app remembers the UTC offset of each place, so travel mode and satellite dates are correct before new weather loads. The IANA time zone is used when Windows has time zone data.
- The mini window, tray tooltip and Settings show the last check time.
- The weekly offline test workflow runs the compile check and the new checks on Windows.
- The version is now 1.3.0.

### Fixed
- A Windows toast rejected by Focus Assist or a policy no longer hides the alert for good.
- The alerts page says which official warning service covers the current country, and warns when the DWD feed cannot be reached.
- The alerts page shows the sent, pending, cooldown, failed, delayed and missed states in plain language.
- Alerts sent after the PC wakes up are labelled "Delayed".

### Notes
- The exe is still unsigned because no code-signing certificate is available. SHA-256 verification detects a changed download, but it does not prove who built the file. See README for the signing steps and the SignPath Foundation option.
- Existing releases before 1.3.0 do not have `SHA256SUMS.txt`. The 1.2.5 updater does not check it; updates released after 1.3.0 must include it.

## 1.2.5 - 2026-12-15

### Added
- **Your own alert rules.** Set your own wind gust, rain, heat and cold limits, and a pressure-drop rule. Your rule replaces the general forecast alert for the same type. A more severe official warning is never hidden.
- **Radar warning areas.** The radar shows US NWS warning polygons and GDACS disaster circles. Select one to open the alerts page.
- **Forecast confidence.** A confidence label and a per-day temperature and rain spread show how much the forecast models disagree.
- **Past-years comparison.** The forecast page compares this week with the 2016–2025 average for the place.
- **Air and pollen forecast.** The health page has a 24-hour air quality chart and a 3-day pollen outlook.
- **Best outdoor window.** The dashboard finds a dry daylight window in the next 12 hours. It also shows the 08:00 rain chance for two places.
- **Notification reasons.** A saved list says why each alert did or did not send a popup: sent, muted, quiet hours, snoozed, or notifications off.
- **Voice alerts.** Read new alerts aloud with a Windows voice. Choose the voice and speed, test it, and read the daily briefing.
- **Weather diary.** Save one row per day with the high, low, rain, wind and alert count. See all-time records and export a CSV file.
- **Seasonal mute.** Pause one alert type for 7, 30 or 90 days, or until a date you choose.
- **Travel mode.** Switch to another saved place for 3, 7 or 14 days. The app returns to your home place when the trip ends.

### Changed
- The dashboard best-window line uses daylight hours only.
- The forecast page shows a confidence label and a per-day spread.
- The health page has a forecast chart for air quality and a pollen outlook.
- The alerts page has a notification log and a weather diary. The diary stores forecast values, not measured station observations.
- Voice alerts use the default Windows voice unless you choose another installed voice.
- The version is now 1.2.5.

### Fixed
- A lower custom rule can no longer hide a more severe built-in warning.
- Seasonal mute and travel mode now end on the correct date.
- The best outdoor window no longer picks a time in the middle of the night.
- Travel settings refresh when the active place or trip changes.
- The climate comparison is cached after a failed request, so it does not retry on every refresh.

### Notes
- The exe is still unsigned. A code-signing certificate is needed, or a SignPath Foundation application for an open-source project.

## 1.2.4 - 2026-12-14

### Added
- **Download and install.** Settings > Windows and app > Updates has a new button. It downloads the new exe, checks the Windows file version and size, closes the app, replaces the old file and starts the new version. Places, settings, sounds and history stay.
- A notification says when the new version is running.

### Changed
- A fresh download starts with the setup wizard. An update keeps the settings, so the setup does not run again.
- The update note now describes the download and install.

### Notes
- The exe is still unsigned. A code-signing certificate is needed, or a SignPath Foundation application for an open-source project.

## 1.2.3 - 2026-12-13

### Fixed
- The forecast week now starts on the local date. It no longer shows yesterday as "Today".
- Today's high, low, rain, UV, wind and sun times now use today's data.
- The dashboard week starts on the same day as the forecast page.

## 1.2.2 - 2026-12-13

### Added
- The app icon now appears on the taskbar, title bar, Alt-Tab list, settings dialogs and Windows notifications.

### Changed
- The exe is smaller: 13 MB instead of 18.7 MB. Unused image codecs (AVIF, WebP, colour management and FreeType) are no longer included.

### Fixed
- The taskbar groups the window under the app id before the window is created, so Windows uses the app icon.
- The notification icon now works when the app runs from source, not only from the exe.

## 1.2.1 - 2026-12-13

### Changed
- Up to four places are now checked at the same time, so more watched places do not make the active place wait as long.
- The watched-place list is always limited to eight, including imported settings and the place picker.
- The main notification labels, alert labels and mini-window text now use the selected language.

### Fixed
- A place import with more than eight places could hide the extra places from the cap.

## 1.2.0 - 2026-12-13

### Added
- **Notification-area icon.** A tray icon with Open, Refresh, Mini window, Pause, Snooze, Settings and Quit. The tooltip shows the temperature and alert count.
- **Per-type notification switches.** Choose which alert types can send a notification: tornado, thunderstorm, flood, tsunami, tropical cyclone, high wind, heat, cold, snow, ice, fog, rain, wildfire, dust, UV, air quality and pollen.
- **Keyboard shortcuts.** Ctrl+1 to Ctrl+7 switch pages, Ctrl+F searches for a place, Ctrl+M toggles the mini window, Ctrl+R or F5 refreshes, Space plays or pauses the radar and Esc closes a toast.
- **Manual tone picker.** Choose any of the 18 emergency patterns instead of the automatic country tone. Each pattern can be played before you use it.
- **Mini window.** A small always-on-top card with the temperature, condition, place and alert count. Drag it anywhere; the position is saved.
- **Multiple places.** Watch up to 8 places at once. The place menu switches the active place; every place is checked for alerts and its name is added to the notification.
- **Rain start nowcast.** The dashboard says "Rain now" or "Rain in 15 min" from 15-minute precipitation data for the next 2 hours.
- **Yesterday comparison.** See how much warmer or colder it is than the same hour yesterday.
- **Health page.** Air quality (European and US AQI, PM2.5, PM10, ozone), pollen (Europe), UV index, visibility, dew point, and sea and surf data (wave height, period, direction and sea temperature) near the coast.
- **More official alerts.** NOAA Storm Prediction Center Day 1 outlooks for the US, and Environment and Climate Change Canada alerts.
- **Toast buttons.** Severe notifications have **Open radar** and **Snooze 1 hour** buttons. If Windows does not support toast buttons, a plain notification is sent instead.
- **Quiet hours and snooze.** Set a quiet range; severe alerts can still pass. Snooze all alerts for one hour from the tray or a toast.
- **Daily briefing.** One summary toast each day at the time you choose, with high, low, rain and active alerts.
- **Recent alert history.** The alerts page lists the last alerts with time and place.
- **Settings export, import and reset.** Move your settings to another PC or start again.
- **Update check.** The app reads the latest GitHub release once a day and shows a notification when a newer version exists. You can also check from Settings.
- **Accessibility.** Text sizes of 100%, 125% and 150%, and a high-contrast theme.
- **Spanish, German and French interface.** Weather feed text stays in the language of the provider.

### Changed
- Eight themes: Graphite, Slate, Ocean, Ember, Violet, Terminal, Paper and High contrast.
- The app now shows the place name on each alert in the list and in notifications.
- The dashboard uses the free 15-minute forecast for the rain-start line, not radar estimates.
- Settings is split into clear sections: Places, Units, Refresh, Notifications, Alert sounds, Data and privacy, Windows and app.
- The version is now 1.2.0.

### Fixed
- A cached weather report is only reused for the place it belongs to, so a new or switched place never shows another place's weather.
- The tray icon uses 64-bit-safe Windows calls for its window and menu handles.
- Toast action buttons fall back to a plain notification when the Windows build rejects them.
- A colour helper used by danger buttons no longer fails.

## 1.1.3 - 2026-12-13

### Changed
- **United States: the full EAS attention signal.** The US tone is now 8 seconds of the real Emergency Alert System / Wireless Emergency Alerts signal. The 853 Hz and 960 Hz tones sound at the same time, as the standard requires; the 107 Hz beat makes the loud, buzzing sound. Canada uses the same North American signal.
- The Settings note shows "EAS attention signal (853+960 Hz, 8 s)" in place of "two-tone".
- Tone files are rebuilt once after this change, so the new US sound replaces the old short one.

## 1.1.2 - 2026-12-13

### Changed
- **Emergency tones now differ around the world.** There are 15 patterns instead of one shared two-tone:
  - United States, Canada: EAS two-tone.
  - Japan: descending chime.
  - United Kingdom, Ireland: double siren.
  - Netherlands: fast hi-lo.
  - Germany, Austria, Switzerland: long siren wail.
  - France, Belgium, Luxembourg, Monaco: double wail.
  - Sweden, Norway, Denmark, Finland, Iceland, Baltics: three siren pulses.
  - Eastern Europe and Central Asia: air-raid siren.
  - Italy, Spain, Portugal, Greece, Turkey: short two-tone.
  - China, Korea, Mongolia: four-note rise.
  - South Asia: long wail and three beeps.
  - South-East Asia: four-note echo.
  - Australia, New Zealand: three rising wails.
  - Pacific islands: rising arpeggio.
  - Latin America and the Caribbean: fast warble.
  - Middle East and North Africa: long tone pair.
  - Africa: low double pulse, then a high note.
  - Everywhere else: three rising notes.
- Settings → Alert sounds shows the tone name next to the test button, for example "Tone: DE · long siren wail".
- Old cached tones are removed and rebuilt automatically.

## 1.1.1 - 2026-12-13

### Fixed
- **The app now has its own name in Windows notifications.** The app registers its own Windows app id, so the notification header says "Weather Alert Monitor" instead of "Windows PowerShell". If Windows rejects the id, the old method still sends the notification.
- **Test notifications now play a sound.** The test button in Settings plays your emergency tone, or your own file for Flash Flood, and tells you which one. It also warns you when sound is off.
- **New volume control** in Settings → Alert sounds (25, 50, 75 or 100%). Changing it plays the tone so you can hear the level.
- **Sounds play even when the audio driver rejects the media player call.** For `.wav` files the app falls back to the Windows sound player.

## 1.1.0 - 2026-12-13

### Added
- **Themes.** Seven built-in looks: Graphite, Slate, Ocean, Ember, Violet, Terminal and Paper (light).
- **Custom theme builder.** Pick your own background, card, accent, text and secondary colours, and choose sharp, soft or round corners. The app rebuilds with the new look at once.
- **Country emergency tone.** A tornado, tsunami, flash flood, severe storm or cyclone alert now plays the emergency tone of the country you monitor when no custom `.mp3` is set. The United States and Canada use the two-tone attention signal; Japan, the Netherlands, the United Kingdom, Ireland, Australia and New Zealand have their own patterns; other countries use the two-tone signal. You can turn it off or test it in Settings.
- **Tsunami alerts.** Tsunami is now its own alert type, with the NWS and GDACS feeds, a wave icon and a fourth sound slot.

### Changed
- **Sharper design.** Card corners are square by default. Icons are drawn at 5x and scaled down, so they are crisp.
- **Fixed card outlines.** A spline bug could draw a diagonal line across a card, for example over the pressure card. Cards now use plain corners and clean edges.
- The alert toast has a square shape, a thin border and a clean accent bar.
- GDACS alerts (floods, cyclones, wildfires, tsunamis) now use your file or the country tone too.
- Custom colours that are hard to read are adjusted on save, so text stays visible.
- The welcome wizard has four sound slots and mentions the country tone.

## 1.0.1 - 2026-12-13

### Fixed
- **GDACS notifications now arrive.** Links with `&` in them broke the Windows toast, so worldwide disaster alerts were shown in the app but never as a notification.
- **No more frozen data after "Run setup again".** A widget error could stop the update queue for the rest of the session.
- **Offline start recovers by itself.** The app retries every minute and shows the error on the dashboard instead of loading forever.
- **Hurricanes are no longer labelled as floods** when the text mentions coastal flooding.
- **Custom sounds are checked before they are saved.** Windows must be able to play the file, and only `.mp3` and `.wav` are accepted.
- **Skip setup no longer picks London for you.** The app opens Settings and asks for a real place.
- Toast messages are sent in the background, so a slow PowerShell start cannot freeze the window.

## 1.0.0 - 2026-12-13

### Added
- **First-run setup wizard.** Pick a place, units, refresh time, alert sounds and notifications.
- **Worldwide weather** from Open-Meteo. Any town on Earth works, with automatic time zone.
- **Current conditions:** temperature, feels-like temperature, humidity, wind speed and direction, wind gusts, pressure, cloud cover, UV index and visibility.
- **Animated rain radar** with the last two hours of RainViewer frames and a 30-minute nowcast. Pan, zoom and a play/pause timeline are included.
- **7-day forecast and a 24-hour chart**, with rain probability, wind and UV details.
- **Alert engine** with two sources:
  - Official products from the US National Weather Service.
  - Worldwide disaster reports from GDACS for cyclones, floods and wildfires.
  - Local analysis of forecast data for heat, cold, wind, heavy rain, flash floods, thunderstorms, snow, ice, fog and extreme UV.
- **Windows toast notifications** for every new alert, plus taskbar flashing.
- **Custom alert sounds.** Use your own .mp3 for Tornado Warning, Severe Thunderstorm Warning and Flash Flood Warning. Built-in tones are used when no file is set.
- **Configurable refresh** from 1 to 60 minutes, 5 minutes by default.
- **Animations:** animated weather artwork that follows the conditions, live gauges, a rotating wind compass, count-up numbers, animated radar playback, sliding notifications and soft page transitions.
- **Offline copy.** The last successful weather report is saved and shown when the connection drops.
- **Light and dark aware color palette** tuned for long sessions.
- **In-app changelog** and this file.

### Notes
- All data sources are free and need no account, API key or payment.
- Radar coverage depends on the radar network near you. Outside radar coverage the map still works.
- Official government alerts are available where a free feed exists. Everywhere else the app derives warnings from the forecast and from GDACS.
