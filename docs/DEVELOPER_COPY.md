# Developer copy

`WeatherAlertMonitorDev.exe` is a separate copy of Weather Alert Monitor for
recording videos and trying scenes without waiting for real weather alerts.
The normal `WeatherAlertMonitor.exe` is not changed.

The main window shows the usual app name, version and pages. A separate
**Director** window holds the controls. No label in either window calls the
copy or its data a test, demo or simulation.

## Build

```powershell
.\build_dev.ps1
```

The build writes `dist\WeatherAlertMonitorDev.exe`. It does not overwrite
`dist\WeatherAlertMonitor.exe` or `dist\SHA256SUMS.txt`.

## Open

Start `WeatherAlertMonitorDev.exe`. The Director window opens at the right
side of the screen shortly after the main window.

- Press **Ctrl+Shift+D** to show or hide Director.
- Press **Keep on top** to keep Director above the main window.
- Director closes with its own close button. The main app stays open.

## Director tabs

### Weather

Pick a **Scene preset**: Clear day, Partly cloudy, Clear night, Heat wave,
Thunderstorm, Tornado outbreak, Flash flood, Winter blizzard, Freezing rain,
Dense fog, Windstorm, Extreme cold, Tropical cyclone or Coastal calm.

A preset applies at once. Edit any value and press **Apply scene** for a custom
scene:

- Temperature, feels like, condition, daytime, high and low
- Rain chance, humidity, wind, gusts, wind direction
- Pressure, cloud cover, rain, snow, visibility and UV
- Week pattern, confidence, normal high and normal rain

**Forecast alerts from weather** is off by default. Turn it on to use the
normal forecast rules with the values above (for example, a Thunderstorm scene
gives a thunderstorm alert). Turn it off to show only alerts from the Alerts
tab.

### Health

Pick a **Health preset** or edit the values and press **Apply health data**:
EU and US AQI, PM2.5, PM10, ozone, NO2, six pollen types, wave height, wave
period, sea temperature and wave direction.

Leave pollen or wave values blank to hide those readings. Tick **Air quality
unavailable** to hide air data.

### Alerts

1. Pick a **Template** or fill the fields yourself.
2. Set title, severity, category, kind, source, area, headline, description,
   what to do and link.
3. Keep **Send notification** ticked, then press **Save alert**. The alert is
   added to the alert list and shown at once with the normal in-app banner and
   a Windows notification.
4. Press **Notify** on any saved alert to send it again.
5. Untick **Send notification** to save an alert without a popup.

Saved alerts show on the active place from the Place tab. **Load** puts an
alert back in the fields for editing. **Update alert** saves the change.
**Remove** deletes one alert. **Clear scene alerts** deletes all of them.
**Reset delivery** clears seen marks, cooldowns and the alert history so you
can start a new take.

The Notify button sends the alert even when notifications are snoozed, quiet
hours are on or the alert type is muted. Your saved preferences are restored
after the alert goes out.

### Place

Pick a **Quick place**: Berlin, London, New York, Miami, Toronto, Paris, Tokyo
or Sydney. Each sets coordinates and a UTC offset.

For another location, fill **Custom place** with a name, region, country,
country code, latitude, longitude and UTC offset in hours, then press
**Set place**. The scene uses that place for the weather, health and alerts,
and replaces any earlier scene place.

If the normal first-run setup is open, setting a place from Director finishes
setup and opens the normal app pages.

## What is separate

- Data folder: `%LOCALAPPDATA%\WeatherAlertMonitorDev`
  (settings, cache, history, logs and `director_scene.json`)
- Single-instance mutex: `WeatherAlertMonitorDev.Running`
- Autostart task and Run value: `WeatherAlertMonitorDev`
- Update check: always reports the current version, so the copy does not
  offer updates
- Notification links: the copy uses its own `wamdev://` link handler, so
  clicks and action buttons on its Windows notifications open the developer
  copy. The normal app's `wam://` handler is not replaced.

The normal app keeps its own data, single-instance check, autostart entry and
updates. The developer copy shares the Windows notification app name so
notifications look the same.

The Director scene uses one place. Setting a place from Director replaces the
watched place list with that place, so the weather, header and forecast alerts
stay on the selected location.

## Limits

The Radar page uses the normal live radar imagery (RainViewer and NASA map
tiles). Director does not change radar images or official warning polygons.

## Saved scene

Director saves `director_scene.json` in its data folder. Weather, health,
preset names, the forecast toggle and saved alerts are loaded on the next
start and applied when you set a place or change a value.
