<p align="center">
  <img src="intensive_mapping_assist/resources/icon.svg" width="96" alt="Intensive Mapping Assist logo">
</p>

<h1 align="center">Intensive Mapping Assist</h1>

<p align="center">
  Practical QGIS mapping tools for long digitizing and review sessions.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/QGIS-3.28%2B-589632?logo=qgis&logoColor=white" alt="QGIS 3.28+">
  <img src="https://img.shields.io/badge/Qt-5%20%2F%206%20Ready-41CD52?logo=qt&logoColor=white" alt="Qt5 and Qt6 ready">
  <img src="https://img.shields.io/badge/Dependencies-None-0D9488" alt="No external dependencies">
  <img src="https://img.shields.io/badge/License-GPL%20v3.0-blue" alt="GPL v3.0">
  <img src="https://img.shields.io/badge/Version-1.0.2-f59e0b" alt="Version 1.0.2">
</p>

<p align="center">
  <img src="docs/screenshots/hero_overview.png" width="100%" alt="Intensive Mapping Assist next to two aligned QGIS map views">
</p>

---

## About this plugin

When you spend hours digitizing or checking imagery in QGIS, small frustrations add up quickly. It is easy to zoom out by mistake, lose space to map view headers, switch formats when pasting coordinates, or forget to rest your eyes and save your project.

Intensive Mapping Assist puts a small set of everyday tools into one compact panel. It runs without external Python packages and does not alter your QGIS core files or layers.

---

## Main features

### 1. Synchronized crosshair
- Shows a full-canvas crosshair that stays aligned across one or more open map views, including views created with **View > New Map View**.
- Switch between **Follow Cursor** and **Stationary (Pin)** modes. Pinning (default `` ` ``) locks the displayed coordinate, copies it to your clipboard and history list, and restores your normal mouse cursor.
- Choose from four styles (`Center-Gap Reticle`, `Classic Solid`, `Reference Box`, and `Dashed`), pick preset or custom colors, and adjust line thickness (1 to 3 px).
- Move the pinned crosshair N, S, E, or W by a configurable distance in metres (default 10 m).
- Leaves your normal editing and digitizing tool cursors alone while they are active.

### 2. Live coordinates and Go-To (5 formats)
Built-in conversions with no extra libraries required:
- **MGRS** (`48M YT 02170 17020`)
- **Lat/Lon DD** (`-6.175392, 106.827153`, adjustable decimal places)
- **Lat/Lon DMS** (`6°10'31.41"S, 106°49'37.75"E`)
- **UTM** (`48S 702170.00E 9317020.00N`, accepts `N/S` or MGRS band letters)
- **Plus Codes / Open Location Code** (`6P58RRFG+RVV`)

You can paste any of these five formats into the **Go To** box, even when the dropdown is set to a different format. The plugin detects the format automatically, centres all open map views, and pins the crosshair at that spot.

### 3. Adjustable live scale bar (tick marks)
An on-screen ruler drawn directly on the map canvas so you can judge real-world sizes while digitizing:
- **Auto-Nice mode** picks clean intervals as you zoom in or out, while **Fixed Ground Length mode** keeps a constant length (useful when checking a minimum mapping size).
- **Four styles:** `Tick Marks (Ruler)`, `L-Bracket (H+V)` (shows horizontal and vertical lengths together), `Alternating Bar`, and `Minimal Ticks`.
- **Units:** `Auto (m/km)`, `Meters (m)`, `Kilometers (km)`, `Feet / Miles`, and `Nautical Miles`.
- Adjust the number of divisions (2 to 10), minor half-step ticks, position, target width, color, opacity, optional backdrop, and whether it appears on the main view only or all map views.

<p align="center">
  <img src="docs/screenshots/scale_bar_styles.png" width="100%" alt="Comparison of the four live scale bar styles">
</p>

### 4. Split view lock, header hiding, and scale lock
- **Lock 50/50 Split** balances the main canvas and a docked second map view to equal widths (within 2 px) whenever you resize the QGIS window.
- **Hide Map Headers** hides dock title bars on any docked map view. You can also hide the internal mini-toolbar inside native QGIS New Map View docks. Everything is restored when you turn the option off, float the view, or unload the plugin.
- **Scale Lock** gives you an editable dropdown with common presets (`1:500` to `1:250,000`, customizable in Settings) and accepts any custom scale you type (such as `12500` or `1:17,500`). Turning Lock on stops accidental scroll-zoom changes while keeping panning smooth.

### 5. Compact panel that remembers your setup
The panel saves all settings and restores its last dock area, floating state, size, and visibility the next time you open QGIS.

<p align="center">
  <img src="docs/screenshots/dock_panel.png" width="88%" alt="Both tabs of the Intensive Mapping Assist panel">
</p>

### 6. Break timer with cute avatars and save reminder
- **Break timer:** choose an interval from 5 to 120 minutes, see active session time and countdown, snooze, reset the break counter, and auto-pause when QGIS is minimized or closed. Daily totals are saved locally in your QGIS profile folder.
- **8 original GPL-safe SVG avatars:** Glasses Cat, Ergo Pup, Bubbly Sponge, Trio Bears, Cheerful Twins, Chill Capybara, Red Panda, and Carto Owl. Pick a single avatar, use **Rotate All** or **Random**, or browse for your own local `.png`, `.svg`, or `.jpg` image.
- **Project save reminder:** tracks whether your QGIS project has unsaved changes (`isDirty()`) and resets automatically when you save. Choose between a **Canvas Message Bar** banner at the top of the map or a **Fun Pop-up Modal**, both with a one-click **Save Now** button.

<p align="center">
  <img src="docs/screenshots/avatars_and_modals.png" width="100%" alt="Break and save reminder modals alongside the eight built-in avatars">
</p>

### 7. Single Settings window and customizable shortcuts
Clicking the gear icon opens one window with five sections: **Viewport & Scale**, **Crosshair & Coords**, **Live Scale Bar**, **Timers & Avatars**, and **Keyboard Shortcuts**. Duplicate shortcuts are highlighted in red, and overlaps with common built-in QGIS shortcuts show a warning.

<p align="center">
  <img src="docs/screenshots/unified_settings.png" width="92%" alt="Unified Settings dialog showing the avatar gallery">
</p>

---

## Default keyboard shortcuts

You can change or clear any shortcut in **Settings > Keyboard Shortcuts**.

| Action | Default shortcut |
|---|---|
| Pin / Unpin Crosshair | `` ` `` (Backtick) |
| Toggle Crosshair | `Alt+Shift+C` |
| Copy Live Coordinate | `Alt+Shift+X` |
| Cycle Coordinate Format | `Alt+Shift+F` |
| Toggle Lock 50/50 Split | `Alt+Shift+S` |
| Toggle Hide Map Headers | `Alt+Shift+H` |
| Toggle Lock Scale | `Alt+Shift+L` |
| Toggle Live Scale Bar | `Alt+Shift+R` |
| Start / Pause Break Timer | `Alt+Shift+T` |
| Trigger Save Reminder Check | `Alt+Shift+V` |
| Nudge Crosshair N / S / W / E | `Alt+Shift+Up` / `Down` / `Left` / `Right` |

---

## Installation

### Option 1: QGIS Plugin Manager (after approval in the official repository)
1. Open QGIS and go to **Plugins > Manage and Install Plugins...**
2. Search for **Intensive Mapping Assist**.
3. Click **Install Plugin**.

### Option 2: Install from ZIP (available now)
1. Download `intensive_mapping_assist_v1.0.2.zip` from the [GitHub Releases](https://github.com/AkramSP/intensive-mapping-assist/releases) page.
2. Open QGIS and go to **Plugins > Manage and Install Plugins... > Install from ZIP**.
3. Select the downloaded ZIP file and click **Install Plugin**.
4. Make sure **Intensive Mapping Assist** is ticked under the **Installed** tab.

### Option 3: Manual install from source
```bash
git clone https://github.com/AkramSP/intensive-mapping-assist.git
```
Copy the inner `intensive_mapping_assist/` folder into your QGIS profile's `python/plugins/` directory:
- **Windows:** `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`
- **macOS:** `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`
- **Linux:** `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`

Restart QGIS and enable the plugin in Plugin Manager.

---

## Testing and building from source

Run these commands using your QGIS Python environment:

```bash
# Run the unit tests
python -m unittest discover -s tests -v

# Validate metadata and build the release ZIP
python build_release.py
```

---

## Changelog

### 1.0.2
- Resolved all QGIS repository security scan findings (replaced `random` with `secrets` and logged handled exceptions).
- Updated all Qt imports, dialog `exec()` calls, and scoped enums for full Qt5 and Qt6 compatibility.
- Cleaned up code comments and formatting.

### 1.0.1
- Renamed the main tab to "Mapping Tools" and simplified technical wording across the plugin and documentation.
- Shortened the plugin description, metadata, and changelog for easier reading.
- Cleaned up documentation wording and removed internal files from the repository.

### 1.0.0
- Initial public release with synchronized crosshair, 5-format coordinates, live tick-mark scale bar, 50/50 split lock, header hiding, scale lock, unified settings, break timer with 8 avatars, and project save reminder.

---

## License and contact

- **License:** [GNU General Public License v3.0 (GPL-3.0)](LICENSE)
- **Author:** Akram Prihanantya ([akram.prihanantya@gmail.com](mailto:akram.prihanantya@gmail.com))
- **Bug reports and suggestions:** [GitHub Issues](https://github.com/AkramSP/intensive-mapping-assist/issues)
