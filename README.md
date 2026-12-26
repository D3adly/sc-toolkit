# Uplink by sc-toolbox.com

**Uplink: a Star Citizen companion launcher with an in-game overlay, for Windows and Linux.** Part of [sc-toolbox.com](https://sc-toolbox.com).

> [!IMPORTANT]
> **Unofficial fan project, not affiliated with Cloud Imperium Games.**
> This project is not affiliated with, endorsed, sponsored or approved by Cloud
> Imperium Games, Roberts Space Industries or any company of the Cloud Imperium
> group. It is a hobby fan project, made for fun and shared for free.
>
> **It is only a wrapper around Star Citizen.** It doesn't include, modify or
> redistribute the game or any of its files. It starts the game through your own
> installed RSI Launcher, backs up your own settings, and reads data from your own
> local installation to display it to you.
>
> Star Citizen®, Squadron 42®, Roberts Space Industries®, Cloud Imperium® and all
> related names, logos, ships, artwork and game data are trademarks and/or
> copyrighted property of **Cloud Imperium Rights LLC** and **Cloud Imperium Rights
> Ltd.** All rights belong to their respective owners.
>
> *This site is not endorsed by or affiliated with the Cloud Imperium or Roberts Space
> Industries group of companies. All game content and materials are copyright Cloud
> Imperium Rights LLC and Cloud Imperium Rights Ltd.. Star Citizen®, Squadron 42®,
> Roberts Space Industries®, and Cloud Imperium® are registered trademarks of Cloud
> Imperium Rights LLC. All rights reserved.*

## Credits: community tools and data

Several features rely on the work of other community members. All credit for their
data and tools goes to them:

| What | Used for | By |
|---|---|---|
| [StarStrings](https://github.com/MrKraken/StarStrings) | The community translation the launcher installs and updates | [MrKraken](https://github.com/MrKraken) |
| [One-page guides & maps](https://mrkraken.space/one-page-guides/) | The **SC Maps** viewer (location and mission maps, shown in the launcher) | [Mr Kraken](https://mrkraken.space/) |
| [Salvaged components spreadsheet](https://docs.google.com/spreadsheets/d/1UyZsa8HPKdwbofoFD3Ve1RhRAtGiG_CZaOUXtM-vEbU) | Salvage Claims: which parts come off each ship, sell/dismantle prices, cargo and fees | [u/PiibaManetta](https://www.reddit.com/user/PiibaManetta/) ([*Salvaged components guide*](https://www.reddit.com/r/starcitizen/comments/1u94sre/salvaged_components_guide/) on r/starcitizen) |
| [UEX Corp](https://uexcorp.space/) | Commodity prices for salvage cargo (via the public UEX API) | The UEX Corp team |
| [LUG Helper](https://github.com/starcitizen-lug/lug-helper) | Its `sc-launch.sh` starts the game on Linux | [Star Citizen Linux Users Group](https://github.com/starcitizen-lug) |
| [VKB-Sim](https://www.vkb-sim.pro/) | Joystick photos in the bindings view (downloaded from VKB, not bundled) | VKB-Sim |
| [Logitech G](https://www.logitechg.com/) | X56 stick and throttle photos in the bindings view (downloaded from Logitech, not bundled) | Logitech |
| [Joystick Diagrams](https://github.com/Rexeh/joystick-diagrams) | Its community X56 templates, used to cross-check the X56 button map | Rexeh and contributors |
| [Star Citizen Wiki](https://starcitizen.tools/) ([API](https://api.star-citizen.wiki/)) | **My Ships**: the ship list (including ships in concept and their loaners), game ids and ship pictures (CC BY-SA 4.0) | The Star Citizen Wiki community |
| [Erkul](https://www.erkul.games/) | The Erkul button on each ship in My Ships opens the ship there | Erkul |
| [SC Miner](https://scminer.rocks/data/refineries) | Starting values of the refining table (best-method yield) behind the craft list's ore amounts | The SC Miner team |
| [unp4k](https://github.com/dolkensp/unp4k) | How Data.p4k stores its few encrypted files (the vehicle definitions): format and key | [dolkensp](https://github.com/dolkensp) |

Quick links in the launcher also point to [SCMDB](https://scmdb.net/),
[Erkul](https://erkul.games/), [UEX Corp](https://uexcorp.space/) and
[GameGlass](https://gameglass.gg/), each made by their own creators.

> [!TIP]
> **If you find the data useful, please support the original authors.** Visit their
> sites, star their repositories, and check whether they accept donations or
> Patreon/Ko-fi support. This launcher only shows their work in one place; they do
> the hard part.

---

A companion launcher for Star Citizen on **Linux** and **Windows**. It starts the game
through your normal RSI Launcher. Around that, it keeps your keybinds backed up, and
it adds a few tools that read their data straight from your own game files.

> Windows support is in testing. Linux (Wine / LUG Helper) is the platform it's
> used on daily.

## Features

- **One-click START** with keybind safety. Before launching it can restore a
  backup or a saved binding profile. Every time **the game** closes, it backs up
  your keybinds and control mappings right away (the RSI Launcher can stay open),
  but only when something changed. Old backups are
  pruned automatically.
- **Joystick bindings viewer and editor.** A manual-style picture of your stick
  with every Star Citizen action bound to each button. Rebind by pressing the
  button, and save the result as a named profile to load at launch. The game's own
  files are never edited.
- **Mining Finder.** Pick one or more resources and see every location that has
  them. For each place it shows the rock types, how likely each is to spawn, its
  radar signature (with totals for groups of rocks), how much of your resource it
  holds, and the chance of each quality.
- **Salvage Claims.** For each Adagio salvage-claim difficulty: which ships can
  spawn, their components (and whether they come off), sell vs dismantle prices,
  and cargo aboard priced at UEX averages.
- **StarStrings updater.** Installs the StarStrings community translation, only
  when it matches your game build.
- **SC Maps** viewer: Mr Kraken's community one-page guides and maps, opened inside
  the launcher with zoom and pan (downloaded once, then cached for offline use).
- **My Stats.** Your statistics from the game's own logs (`Game.log` and the
  `logbackups` folder, as far back as the game keeps them), all time or for your last
  session. It covers play time, missions (completed, failed, reputation, contractors),
  blueprints received (grouped by type, with a type filter), travel, ships flown,
  deaths and losses, and refinery work orders completed. Money isn't counted: most
  mission rewards aren't in the log, so the totals couldn't be right.
- **My Ships.** A hangar tracker: add the ships you own, pledged on the store or
  bought in game (gold or steel-blue outline), as a grid of cards with pictures.
  Filter by role, size, purchase and status, sort, give a ship your own name, note
  its insurance. Ships still in concept show their loaners; each released ship has an
  **Erkul** button. Click a ship for its details: the default loadout and stats (speeds,
  shields, hull, power balance, cooling, quantum, fuel, cargo, crew), read from your game
  files once per patch. The ship list comes from the Star Citizen Wiki (updated weekly);
  your hangar stays on your PC (`hangar.json` in the app's data folder).
- **Live log reader** (the **LIVE LOG** switch in the left panel, off by default). While you play, it
  follows the current session's `Game.log`, from the moment the game started, even if
  Uplink was opened later. It feeds the overlay's Missions and Session tabs. It
  only reads the log: nothing is sent anywhere.
- **In-game overlay:** Missions, Session, Maps, Mining and Salvage panels on top of
  the game (see [below](#in-game-overlay)).
- **Quick links** to RSI, server status, SCMDB, Erkul and UEX, plus a GameGlass
  shortcut.
- Minimises to the **system tray**, so it keeps running (for the overlay and the
  backup on game exit) without taking space on the taskbar.

Game data (mining, salvage, bindings) is extracted from your installation once
per game patch and cached, so it's always current and works offline.

## Online account (optional)

**Sign in** at the top right of the launcher (next to ⚙), or **Settings → Online account**, links the
launcher to your sc-toolbox.com account, for the online features (Sync online: your stats, ships and blueprints). It opens your
browser; you sign in there and approve
Uplink, and the browser hands the sign-in back to the launcher on this computer only.

- The launcher never sees your Discord or RSI password.
- The sign-in is kept in your system's password store (Windows Credential Manager, or the Secret
  Service on Linux: KWallet or GNOME Keyring), never in a plain file. On Linux without a password
  store, signing in isn't possible.
- *Sign out* revokes the sign-in on the service as well.
- Everything else works the same without an account, offline included.

The service is https://sc-toolbox.com, built in. For development, the `SCT_PORTAL_URL` environment
variable points the launcher at another one (e.g. `SCT_PORTAL_URL=http://localhost:8080 ./run.sh`).

## Game telemetry (Star Citizen 5.0, optional)

From 5.0 the game can send live data to apps on your PC: an official option of the game
(Options → Comms, FOIP, VR & Head Tracking → Game Telemetry). **Use telemetry** under IN GAME
turns it on in the game's `user.cfg` and connects to it. Uplink only reads it: performance (FPS,
ping, server FPS), your aUEC balance, CrimeStat, where you are, quantum travel and your tracked
mission, for the overlay's Session and My Stats → This session. It never sends game actions and
reads nothing from the game's memory.

- **Passphrase.** The game gives telemetry only to apps that send your passphrase. Uplink uses the
  one in your `user.cfg` if you set one, otherwise it asks the first time: paste the in-game
  passphrase, or keep a random one, which Uplink writes into `user.cfg` so the game uses it too.
- **It stays on your PC.** CIG's terms for apps that use telemetry keep it on the player's device,
  so nothing from it is synced online. Your aUEC per session is kept in the app's data folder
  (`money.json`) for My Stats only. Sync online sends only what Game.log records (missions and
  blueprints, once the log confirms them), with telemetry on or off.
- Uplink is an independent fan project, not endorsed or supported by Roberts Space Industries or
  Cloud Imperium.

## In-game overlay

An always-on-top panel with five tools, drawn to sit in the game's visor (thin cyan rims,
square edges). It comes in two layouts; the layout button in its header (a small picture of
the layout it switches to) or **⋯ → Switch to … layout** swaps them:

- **Side panel** (vertical): a tall plate with the tools as tabs along the top.
- **Band** (horizontal): a wide, short strip hanging from the top (or bottom) edge of the
  screen, leaving the game's own side panels free. Each tool shows columns you read at a
  glance, with no scrolling; "+n more ▾" drops the rest of a cut list below the band.

The tools:

- **Missions** (needs LIVE LOG): every mission shows its contractor, reputation and
  item rewards, its type (with Ship combat / FPS combat when it spawns enemies), the
  next objective and the possible blueprints you don't have yet. Click one for its
  objectives, details and blueprint list. The mission whose objective just changed is
  highlighted and moves to the top. Finished missions follow: completed ones, then
  failed or abandoned ones in red.
- **Session** (needs LIVE LOG): your ship, location and whether you're in monitored
  space. It also shows what you've done this session (time played, missions,
  reputation, quantum jumps, deaths, refinery orders), blueprints received and recent
  moments.
- **Maps**, **Mining** and **Salvage**: compact versions of the launcher tools. With
  LIVE LOG on they follow your game: Salvage opens on your active claim's difficulty
  with its ship open, Mining on your system with the places around you first, and Maps
  suggests the guides for your missions and location. Each has a *Stop* switch, and
  nothing moves while the pointer is over the panel. Maps shows a guide filling the
  panel's width; **L** (or ⤢) shows it large, Esc goes back.

Picking a tab opens its panel (keys 1–5 while the overlay has the keyboard); picking it
again folds it back to its header row. The band also folds from the small tab in the middle
of its lower edge, or with Esc.

Switch it on with **IN-GAME OVERLAY** under *IN GAME* in the launcher's left panel. While
it's off, nothing runs and the hotkeys do nothing. Then:

| Default key | Action |
|---|---|
| **F7** | Show / hide the overlay |
| **F8** | Click-through: the overlay stays visible, but clicks go to the game |

Change the keys in **Settings → In-game overlay hotkeys**: an F-key, Insert, Home, End,
Page Up/Down, Pause or Scroll Lock on its own, or a letter/digit with Ctrl, Alt or Meta.
**Settings → In-game overlay → Open the overlay** opens it too. The tray menu has the same actions.

- **Side panel:** drag it by its header; near a screen edge it snaps flush against it. Or put
  it in a corner from **⋯ → Move to**. Resize it from its bottom-right corner: that size is
  used for every tool, and nothing else changes it. Folding or minimising (the arrow-up-to-a-
  line button: one line with the current objective) keeps its top edge in place.
- **Band:** always centred, flush against the top or the bottom of the screen (drag it, or
  **⋯ → Move to**). Drag its left or right edge for its width; its height is S, M or L in ⋯.

**⋯ → Reset position** (or *Reset its position* in Settings) brings it back after changing
monitors. Its layout, position (per screen setup), size and background opacity are
remembered. **Settings → Overlay size** scales its text and controls (90–150 %; Automatic
picks by your screen).

- **Run the game in Borderless mode** (Graphics → Window Mode). Nothing but injected
  overlays can draw over exclusive fullscreen.
- **Anti-cheat safe:** the overlay is an ordinary separate window. It never touches the
  game process (no injection, no hooks), so Easy Anti-Cheat has nothing to object to.
- **Linux, KDE Plasma:** the hotkeys are KDE global shortcuts (listed under *Uplink*
  in System Settings → Shortcuts), so they work whether the game runs through Wine's
  Wayland driver or XWayland. On Wayland the overlay is a layer-shell surface (the
  AppImage brings its own LayerShellQt): KWin keeps it above the game, and clicking it
  doesn't hand the focus back to the game. On Plasma X11 it's an ordinary X11 window.
- **Wayland desktops without layer-shell (e.g. GNOME):** the overlay runs through
  XWayland. Set `SCT_OVERLAY_BACKEND=x11` to force that on any desktop.
- **Other Linux desktops:** the hotkeys use an X11 key grab, which only sees keys while
  an X11/XWayland window has focus. **Steam Deck Game Mode / gamescope is not supported**: gamescope only
  shows the game itself. If the hotkeys don't react, bind a desktop shortcut to
  `SC-Toolkit-linux.AppImage --toggle-overlay` (or `--toggle-clickthrough`).

## Download

Get the latest build for your platform from the
[**Releases page**](../../releases/latest):

| Platform | File |
|---|---|
| Windows 10/11 (64-bit) | [`SC-Toolkit-windows.exe`](../../releases/latest/download/SC-Toolkit-windows.exe) |
| Linux (x86-64) | [`SC-Toolkit-linux.AppImage`](../../releases/latest/download/SC-Toolkit-linux.AppImage) |

Nothing else needs to be installed: Python, Qt and every library are bundled.

**Updates:** Uplink checks for a new version once a day. When there is one, an
*Update* button appears next to the version at the top; it shows what's new and
installs the update with one click (it downloads the whole file, checks it against
GitHub's checksum, replaces the old one and restarts). Nothing is installed unless
you click it. Switch the check off, or opt into beta versions, in Settings. Click the
version at the top any time to see the [changelog](CHANGELOG.md).

### Windows

1. Download `SC-Toolkit-windows.exe` and put it wherever you like.
2. Run it. The exe isn't code-signed, so Windows SmartScreen may say *"Windows
   protected your PC"*. Click **More info → Run anyway** (only the first time).

### Linux

1. Download `SC-Toolkit-linux.AppImage`.
2. Make it executable: right-click → Properties → *Allow executing as program*, or
   `chmod +x SC-Toolkit-linux.AppImage`.
3. Run it. You need a working Star Citizen Wine install, e.g. made with the
   [LUG Helper](https://github.com/starcitizen-lug/lug-helper).

## First-time setup

On first start the launcher opens **Settings** (you can get back there any time
with the ⚙ icon in the title bar). Press **Auto-detect** first; it checks the usual
install locations. Otherwise set:

| Setting | What to pick |
|---|---|
| **Star Citizen LIVE folder** | The `LIVE` folder inside `StarCitizen`, the one containing `Data.p4k`. PTU / EPTU / TECH-PREVIEW next to it are found automatically. On Linux it's inside your Wine prefix: `…/drive_c/Program Files/Roberts Space Industries/StarCitizen/LIVE`. |
| **Launch script** | Windows: `RSI Launcher.exe`. Linux: the script that starts the RSI Launcher, i.e. `sc-launch.sh` in your Wine prefix for LUG Helper installs. |
| **GameGlass** *(optional)* | The GameGlass executable, if you use it. |
| **Backup folder** *(optional)* | Where backups and binding profiles go. The default is the app's data folder. |
| **RSI Launcher log** *(optional, auto-detected)* | The RSI Launcher's `logs/log.log`: `%APPDATA%\rsilauncher\logs\log.log` on Windows, `…/drive_c/users/<you>/AppData/Roaming/rsilauncher/logs/log.log` in the Wine prefix on Linux. Uplink watches it to notice game updates as they happen. |

**Game updates:** Uplink reads the game files once per game version, in the
background, and its tools only use that cached data. While the RSI Launcher installs
an update, the tools keep the previous version's data; when the update is done, Uplink
reads the new files (about 20 seconds) and the tools switch over. No restart needed.

Your settings, backups and cached data live in your user profile, not next to the
program, so replacing the exe or AppImage with a newer version keeps everything:

- Windows: `%LOCALAPPDATA%\sc-toolkit\`
- Linux: `~/.config/sc-toolkit/`, `~/.cache/sc-toolkit/`,
  `~/.local/share/sc-toolkit/`

## Supported joysticks

The bindings diagram needs a drawing template for each stick model. Currently
supported:

- **VKB Gladiator EVO SCE (Standard grip)**, left and right
- **Logitech / Saitek X56 H.O.T.A.S.**, stick and throttle (both the *Saitek Pro Flight X-56
  Rhino* and the newer Logitech-branded units). The X56's button numbers are fixed, so its
  diagram is filled in from the start; only the few inputs that differ between units (the
  throttle's H and I buttons, SLD slider, mini-stick click and mode switch) need one press each
  in *Identify the rest*.

Any other device still works everywhere else in the launcher (backups, profiles,
the game itself); it just has no diagram yet.

**Want your stick supported?**
[Open a joystick profile request](../../issues/new?template=joystick-profile.yml)
on the Issues page. The form asks for the model, grip, and the device name the
launcher shows. A GitHub account is all you need; please don't send requests by
email.

Found a bug or have an idea? [Open an issue](../../issues/new/choose).

## Running from source

Requires **Python 3.15+**.

```bash
git clone https://github.com/D3adly/sc-toolkit.git
cd sc-toolkit
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip install -r requirements.txt
./run.sh                                    # Windows: .venv\Scripts\python -m app.main
```

Tests (stdlib unittest; the game-file tests run when `SCT_GAME` points at a channel folder such as
`…/StarCitizen/LIVE`, and are skipped otherwise):

```bash
SCT_GAME="/path/to/StarCitizen/LIVE" .venv/bin/python -m unittest discover -s tests -t .
```

## Building & releasing

Builds are made by GitHub Actions ([`.github/workflows/build.yml`](.github/workflows/build.yml))
on Windows and Ubuntu 22.04, smoke-tested, and attached to a GitHub Release:

1. Bump `__version__` in [`app/__init__.py`](app/__init__.py), rename the
   `## Unreleased` section of [`CHANGELOG.md`](CHANGELOG.md) to `## 0.2.0 (YYYY-MM-DD)`
   and commit. That section becomes the release notes (shown in the app before it
   updates); the build fails if it's missing.
2. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
   Tags with a suffix (e.g. `v0.2.0-beta.1`) become pre-releases, which the app only
   offers to people who opted into beta versions.
3. Keep the file names (`SC-Toolkit-windows.exe`, `SC-Toolkit-linux.AppImage`): the
   in-app updater looks for exactly these.
4. Optionally refresh the bundled ship list first (used until the app's first
   download): `.venv/bin/python -m tools.update_ship_snapshot`.

For a test build without a release, run the workflow manually (**Actions → Build &
release → Run workflow**) and download the files from the run's artifacts.

To build locally: `packaging/build_linux.sh` (AppImage) or
`packaging/build_windows.ps1` (exe), with `pyinstaller` installed next to the
requirements.

## Contact

- **Bugs, ideas, joystick profile requests:** please use
  [GitHub Issues](../../issues/new/choose), so everything is tracked in one place and
  other users can find it.
- **Anything else:** you can reach me on Discord as
  [**Butundux**](https://discord.com/users/144121804582158336). The link opens my
  profile, where you can send a friend request.

## License

The source code is licensed under the **GNU General Public License v3.0**; see
[`LICENSE`](LICENSE).

The GPL covers the code only. Artwork and logos in `assets/` belong to their
respective owners and are **not** covered by it:

- **Background wallpaper** (`assets/background.jpg`):
  official *Star Citizen Fankit* wallpaper (SC_26, the Corsair), © Cloud Imperium Rights LLC and
  Cloud Imperium Rights Ltd., used under the
  [Fankit Agreement](https://robertsspaceindustries.com/en/fankit) for this
  non-commercial fan project, with its watermark kept visible as the agreement requires.
- Other Star Citizen / RSI imagery and logos: © Cloud Imperium Rights LLC.
- Link-button icons are the logos of the linked sites (RSI, SCMDB, Erkul, UEX Corp,
  GameGlass, SC Maps, StarStrings) and belong to those projects.
- Joystick photos are not included: they are the manufacturer's copyrighted product
  photos, so Uplink downloads them from the manufacturer's site the first time the
  bindings view needs them instead of redistributing them.

## Disclaimer

Figures such as mining quality odds and salvage values are estimates derived from
game data and community sources; always double-check in game. See the notice at the
top of this page for trademark and affiliation details.
