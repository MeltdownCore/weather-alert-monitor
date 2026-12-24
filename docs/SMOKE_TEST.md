# Manual smoke test checklist

These checks need a real Windows desktop. Run them before a release. The
automated checks in `tools/check_130_features.py`, `tools/check_130_delivery.py`,
`tools/check_131_close.py`, `tools/check_133_admin_start.py` and
`tools/check_125_fixes.py` cover the logic without real toasts or UAC prompts.

## 1. Notification delivery

1. Open **Settings → Notifications** and press **Send test notification**.
   - Expected: a Windows toast appears with the app name **Weather Alert Monitor**.
2. On **Alerts**, press **Test Windows notification**.
   - Expected: a toast appears and the in-app test banner is shown.
3. Turn off **Show Windows notifications**.
   - Expected: the notification log says **Notifications are off**.
4. Turn notifications on, set quiet hours to cover the current time, and wait for
   the next check.
   - Expected: small alerts are logged as **Quiet hours**; an extreme alert still
     passes.
5. Snooze for one hour from the tray or a toast.
   - Expected: new alerts log **All alerts are snoozed** and no toast appears.
6. With Focus Assist or Do Not Disturb on, wait for a new alert (or use a test
   build with a mock alert).
   - Expected: if Windows rejects the toast, the alert stays unread, the log says
     **Windows did not accept the popup (will retry)**, and the in-app banner
     shows. Retries run after 30 seconds and 2 minutes.
7. Restore notifications and confirm the alert is delivered on the next check.

## 2. Toast buttons

1. Wait for a real alert toast or use a test alert.
   - Expected buttons: **Open alerts**, **Open radar**, **Snooze 1 hour**.
2. Press **Open alerts** → the Alerts page opens.
3. Press **Open radar** → the Radar page opens.
4. Press **Snooze 1 hour** → a short confirmation appears and alerts pause.

## 3. Official German warnings (DWD)

1. Add a place in Germany, for example Munich or Berlin, and make it active.
2. Open **Alerts**.
   - Expected: the coverage line says **Official warnings: DWD (Germany)**.
   - If the DWD service cannot be reached, the line also says **Official feed
     is not reachable. Warnings may be missing.** and turns amber.
3. Compare active DWD warnings with the official page
   <https://www.dwd.de/DE/wetter/warnungen_aktuell/warnanwendung_node.html>.
   - Expected: active warnings for the place appear with source **Deutscher
     Wetterdienst (DWD)** and no forecast alert of the same type duplicates them.
4. Switch to a place outside the covered countries.
   - Expected: the coverage line says no official feed covers the country yet.

## 4. Sleep, restart and missed alerts

1. Keep the app open with at least one active alert, then sleep or hibernate the
   PC for at least 3 minutes.
2. Wake the PC.
   - Expected: a refresh starts within a few seconds. New alerts are marked
     **Delayed** in the alerts list and notification log.
3. Close the app completely (choose **Close app** in the close question) while any
   alert is active, wait until it ends, then start the app again.
   - Expected: **While you were away** lists the ended alert as **Missed**.
   - If the alert was sent after the wake-up, the notification log and history
     also say **Delayed**.
4. Check the tray tooltip, mini window and Settings.
   - Expected: each shows the last check time.

## 5. Updates and checksum

1. Build a local exe with `powershell -ExecutionPolicy Bypass -File build.ps1`.
   - Expected: `dist/WeatherAlertMonitor.exe` and `dist/SHA256SUMS.txt` exist.
2. Run `python tools/check_update_install.py`.
   - Expected: all checks pass, including checksum checks.
3. In Settings → Windows and app → Updates, press **Check for updates**.
   - Expected: it either reports the latest version or lists a newer release.
4. If a newer release has both the exe and `SHA256SUMS.txt`, press **Download and
   install**.
   - Expected: the app downloads both files, verifies size, version and SHA-256,
     restarts and shows the new version.
5. Test a release without `SHA256SUMS.txt` or with a wrong hash.
   - Expected: the install stops with **The update failed.** and the app stays
     open. The log says why.

## 6. Air quality missing data

1. Open **Health** with a good connection.
   - Expected: AQI values, advice and the 24-hour chart are shown.
2. Disconnect the network, wait for the next check, then reopen **Health**.
   - Expected: the last good reading is shown with **Showing the last good
     reading from … ago** and **Last good reading: … ago**. No flat zero chart
     appears.
3. Delete `%LOCALAPPDATA%\WeatherAlertMonitor\cache\air.json`, disconnect the
   network and restart the app.
   - Expected: the air card says **No data**, the chart says **No data**, and no
     health alert appears in **Alerts**.

## 7. Alert sound level and cooldown

1. Set **Alert sound level** to **Severe and extreme** and wait for a minor
   alert.
   - Expected: the toast appears without a sound. A severe alert plays a sound.
2. Set **Repeat cooldown** to **30 min**. Send a minor alert of one type, then
   trigger another of the same type and place.
   - Expected: the second one logs **Same type sent recently (cooldown)**.
   - A severe or extreme alert of the same type still sends.

## 8. Travel mode date

1. Add a place in a distant time zone, start travel mode, and check the end date.
2. Remove cached weather for that place or start travel before the first weather
   load.
   - Expected: the end date still uses the target place date from the cached UTC
   offset or its IANA time zone, not the PC date.

## 9. Accessibility

1. In **Settings → Appearance**, set **Motion** to **Reduced**.
   - Expected: page changes do not slide, in-app banners do not slide, and the
     radar does not autoplay. Press Play to start the radar.
2. Press **Tab** repeatedly from the start of the window.
   - Expected: focus moves through the side navigation, header buttons, alert
     filters, switches and Settings controls. The focused control has a visible
     accent border.
3. Use **Return** or **Space** on a focused button, toggle, theme tile or
   navigation item.
   - Expected: it activates. Use Left and Right arrows on segmented controls.
4. Start **Narrator** (Ctrl+Win+Enter) or NVDA and open Dashboard, Alerts, Health
   and Settings.
   - Expected: labels and buttons are read with their names. Report any control
     that is read as "canvas" or "button" without a name.
5. Set **Text size** to 150% and repeat the checks at 100% and 125%.
   - Expected: no clipped text or overlapping controls.

## 10. Close to the system tray

1. Press the window close button (X) or Alt+F4.
   - Expected: a dialog asks **Close Weather Alert Monitor?** with **Send to tray**,
     **Close app** and **Cancel**. The app stays open behind it.
2. Press **Cancel** or Esc.
   - Expected: the dialog closes and the window stays open.
3. Open the mini window (Ctrl+M), press the close button and choose **Send to tray**.
   - Expected: the main window and the mini window disappear, and the tray icon
     stays in the notification area. The app still checks on schedule and sends
     alerts. Start a new alert or wait for the next check and confirm the tray
     tooltip time changes.
4. Double-click the tray icon, choose **Open**, start the app again, or click a
   toast or toast button (for example **Open radar**).
   - Expected: the main window returns, and the mini window returns if it was on.
   - Expected for a toast button: the window returns and the matching page opens.
5. Press the close button again and choose **Close app**.
   - Expected: the app exits and the tray icon disappears.
6. Start the app, hide it to the tray, right-click the tray icon and choose **Quit**.
   - Expected: the app exits at once without the question.
7. Change the language in Settings and press the close button.
   - Expected: the dialog uses the selected language. Press **Send to tray** in
     each language and check that the buttons do not clip.

## 11. Start with Windows as administrator

Use an account in the Windows Administrators group.

1. Open **Settings → Windows and app** and turn on **Start with Windows**.
   - Expected: Windows asks for administrator approval once. After you approve,
     the switch stays on and the note says Windows will start the app with
     administrator permissions after you sign in.
2. Open **Task Scheduler → Task Scheduler Library → WeatherAlertMonitor →
   General**.
   - Expected: **Run with highest privileges** is checked. On **Triggers**, the
     task starts **At log on** for your account. On **Settings**, the task
     restarts after a failure and does not wake the PC.
3. Sign out and sign in again (or restart the PC).
   - Expected: Weather Alert Monitor starts after sign-in without a Windows
     approval prompt. In **Task Manager → Details**, add the **Elevated**
     column: the app shows **Yes**.
4. Check the old Run key is gone: open `regedit` and look at
   `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`.
   - Expected: there is no `WeatherAlertMonitor` value.
5. Turn **Start with Windows** off. Approve the prompt if Windows shows one.
   - Expected: the task is removed from Task Scheduler. Sign out and in again:
     the app does not start by itself.
6. Turn **Start with Windows** on again and press **No** on the Windows prompt.
   - Expected: the switch returns to off and the note says administrator
     approval was cancelled.
7. If an older version left a start entry, open Settings before you change it.
   - Expected: the note says the entry runs without administrator permissions.
     Turn the switch off and on again and approve the prompt to update it.
8. On a standard (non-administrator) Windows account, turn on **Start with
   Windows**.
   - Expected: the switch returns to off and the note says an administrator
     account is needed.

## 12. Outdoors page and hazard timeline legend

1. Open **Outdoors**.
   - Expected: eight cards appear: Snow and ice report, River level watch, Tide and
     coastal flood watch, Tropical cyclone tracker, Wildfire smoke watch, Soil and
     garden watch, Solar output forecast, and Indoor comfort and windows.
   - Expected: with no outdoor data yet, the cards show a clear waiting or no-data
     message instead of an error. With data, each card shows values and a risk chip.
2. Open **Dashboard** and look at the 48-hour hazard timeline.
   - Expected: a legend table below the timeline shows the four color levels (Low,
     Moderate, High, Extreme) with limits for each row that has data.
   - Expected: change **Temperature** to °F and **Wind** to mph in Settings and reopen
     the Dashboard. The limits in the legend table use the chosen units.
   - Expected: when the timeline has no data, the table is hidden.

## 13. Final checks

- Run `python -m compileall -q weather_monitor` → exit code 0.
- Run `python tools/check_130_features.py` → 0 failures.
- Run `python tools/check_130_delivery.py` → 0 failures.
- Run `python tools/check_131_close.py` → 0 failures.
- Run `python tools/check_133_admin_start.py` → 0 failures.
- Run `python tools/check_125_fixes.py` → 0 failures.
- Start the built exe with `dist\WeatherAlertMonitor.exe --selftest` and confirm
  `selftest.log` says `Weather Alert Monitor 1.5.5 selftest` and `done, 0 UI errors`.
- Run `python tools/check_update_install.py` → all checks pass.
