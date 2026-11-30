"""User-editable machine settings, stored as JSON in the per-OS config
directory. Nothing else in the app hardcodes a location on the user's
machine: the game install, launch script, GameGlass and backups all
resolve from here.

`live_dir` points at the game's LIVE folder; the other channels (PTU,
EPTU, TECH-PREVIEW) are its sibling folders, so `game_root` is its parent.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from app import config

SETTINGS_FILE = config.USER_CONFIG_DIR / "settings.json"
DEFAULT_BACKUP_DIR = config.DATA_DIR / "backups"


@dataclass
class Settings:
    live_dir: str = ""        # …/StarCitizen/LIVE
    launch_path: str = ""     # LUG sc-launch.sh (Linux) or RSI Launcher.exe
    gameglass_path: str = ""  # optional
    backup_dir: str = ""      # "" = DEFAULT_BACKUP_DIR
    rsi_log_path: str = ""    # RSI Launcher's logs/log.log: game updates (app.patchwatch)
    overlay_enabled: bool = False                # in-game overlay (and its hotkeys) on/off
    hotkey_overlay: str = "F7"                   # show / hide the overlay
    hotkey_clickthrough: str = "F8"              # overlay click-through on/off
    overlay_scale: str = ""                      # overlay text and controls, %: "" = automatic (by screen)
    gamelog_live_enabled: bool = False           # follow Game.log while playing (app.gamelog)
    sync_enabled: bool = False                   # Sync online (app.sync): needs the live log and a sign-in
    update_check: bool = True                    # look for a new SC-Toolbox once a day (app.updater)
    update_prereleases: bool = False             # include beta versions
    changelog_seen: str = ""                     # version whose What's new was last opened

    @property
    def game_root(self) -> Path | None:
        return Path(self.live_dir).parent if self.live_dir else None

    @property
    def backup_root(self) -> Path:
        return Path(self.backup_dir) if self.backup_dir else DEFAULT_BACKUP_DIR

    @property
    def gameglass(self) -> Path | None:
        return Path(self.gameglass_path) if self.gameglass_path else None

    @property
    def launch(self) -> Path | None:
        return Path(self.launch_path) if self.launch_path else None


def validate_live_dir(path: str) -> str | None:
    """None if `path` looks like a Star Citizen channel folder, else why not."""
    if not path:
        return "Not set"
    p = Path(path)
    if not p.is_dir():
        return "Folder not found"
    if not (p / "Data.p4k").is_file():
        return "No Data.p4k here — pick the LIVE folder inside StarCitizen"
    return None


def validate_file(path: str) -> str | None:
    if not path:
        return "Not set"
    return None if Path(path).is_file() else "File not found"


def load() -> Settings:
    try:
        raw = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return Settings()
    types = {f.name: type(f.default) for f in fields(Settings)}
    values = {}
    for key, value in raw.items():
        if key in types:
            values[key] = (value is True or str(value).lower() == "true") if types[key] is bool else str(value)
    # Beta.4 defaulted to Ctrl+Shift+O/P, but the game gets the Ctrl press
    # too: move anyone still on those to the new defaults.
    for key, old in (("hotkey_overlay", "Ctrl+Shift+O"), ("hotkey_clickthrough", "Ctrl+Shift+P")):
        if values.get(key) == old:
            del values[key]
    return Settings(**values)


def save(settings: Settings) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2))
    tmp.replace(SETTINGS_FILE)


_current: Settings | None = None


def current() -> Settings:
    global _current
    if _current is None:
        _current = load()
    return _current


def apply(settings: Settings) -> None:
    global _current
    save(settings)
    _current = settings


def game_window_mode(live_dir: str) -> str | None:
    """The game's window mode from its settings (attributes.xml WindowMode: 0 windowed, 1 fullscreen,
    2 borderless): "windowed", "fullscreen", "borderless", or None if unknown."""
    if not live_dir:
        return None
    path = Path(live_dir) / "user" / "client" / "0" / "Profiles" / "default" / "attributes.xml"
    try:
        match = re.search(r'<Attr name="WindowMode" value="(\d+)"', path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return {"0": "windowed", "1": "fullscreen", "2": "borderless"}.get(match.group(1)) if match else None


def _live_dir_of_running_game() -> Path | None:
    """The LIVE folder of a running StarCitizen.exe (its working folder or exe, walked up), if any."""
    try:
        import psutil
    except ImportError:
        return None
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info["name"] or "").lower() != "starcitizen.exe":
                continue
            paths = [proc.cwd(), proc.exe()]
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
        for path in paths:
            for folder in (Path(path), *Path(path).parents):
                if validate_live_dir(str(folder)) is None:
                    return folder
    return None


_LOGGED_LIVE = re.compile(r"([A-Za-z]:(?:\\\\|\\)[^\"\r\n()]*?StarCitizen(?:\\\\|\\)LIVE)")


def live_dir_from_rsi_log(log: str) -> Path | None:
    """The newest LIVE folder the RSI Launcher's log names ("C:\\…\\StarCitizen\\LIVE"), Windows only."""
    if not log:
        return None
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace")[-2_000_000:]
    except OSError:
        return None
    found = _LOGGED_LIVE.findall(text)
    return Path(found[-1].replace("\\\\", "\\")) if found else None


def find_rsi_log(live_dir: str = "", launch_path: str = "") -> str:
    """The RSI Launcher's log (…/AppData/Roaming/rsilauncher/logs/log.log).
    It lives in the Windows user profile, not next to the launcher: %APPDATA%
    on Windows; on Linux the Wine prefix's user folder (the prefix is found
    from the game or launch script path)."""
    tail = Path("AppData") / "Roaming" / "rsilauncher" / "logs" / "log.log"
    candidates: list[Path] = []
    if sys.platform.startswith("win"):
        import os

        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "rsilauncher" / "logs" / "log.log")
    else:
        prefixes: list[Path] = []
        for path in (live_dir, launch_path):
            parts = Path(path).parts if path else ()
            if "drive_c" in parts:
                prefixes.append(Path(*parts[:parts.index("drive_c")]))
            elif path:
                prefixes.append(Path(path).parent)      # sc-launch.sh sits in the prefix
        home = Path.home()
        prefixes += [home / "Games" / "star-citizen", home / "Games" / "star-citizen-prefix", home / ".wine",
                     home / "Games" / "lutris" / "star-citizen"]
        for prefix in prefixes:
            users = prefix / "drive_c" / "users"
            if users.is_dir():
                candidates += [user / tail for user in sorted(users.iterdir())]
    return next((str(c) for c in candidates if c.is_file()), "")


def autodetect() -> Settings:
    """Best guesses from standard install locations; empty fields where
    nothing was found.
    """
    found = Settings()
    home = Path.home()
    candidates: list[tuple[Path, Path | None]] = []  # (LIVE dir, launch file)
    if sys.platform.startswith("win"):
        for base in (Path("C:/Program Files"), Path("D:/Program Files"), Path("C:/Games"), Path("D:/Games")):
            rsi = base / "Roberts Space Industries"
            candidates.append((rsi / "StarCitizen" / "LIVE", rsi / "RSI Launcher" / "RSI Launcher.exe"))
    else:
        # LUG Helper's default prefix, then other common Wine managers.
        prefixes = [home / "Games" / "star-citizen", home / "Games" / "star-citizen-prefix",
                    home / ".wine", home / "Games" / "lutris" / "star-citizen"]
        for prefix in prefixes:
            rsi = prefix / "drive_c" / "Program Files" / "Roberts Space Industries"
            candidates.append((rsi / "StarCitizen" / "LIVE", prefix / "sc-launch.sh"))
    running = _live_dir_of_running_game()
    if running:
        candidates.insert(0, (running, None))
    if sys.platform.startswith("win"):
        # Any drive, the usual folder names; then the RSI Launcher's own log, which names the
        # install folder (a custom library folder too).
        import string

        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:/")
            if letter in "AB" or not drive.exists():
                continue
            for sub in ("Program Files/Roberts Space Industries", "Roberts Space Industries",
                        "Games/Roberts Space Industries", "Games", ""):
                candidates.append((drive / sub / "StarCitizen" / "LIVE", None))
        logged = live_dir_from_rsi_log(find_rsi_log())
        if logged:
            candidates.append((logged, None))
    for live, launch in candidates:
        if validate_live_dir(str(live)) is None:
            found.live_dir = str(live)
            if launch is not None and launch.is_file():
                found.launch_path = str(launch)
            break
    found.rsi_log_path = find_rsi_log(found.live_dir, found.launch_path)
    names = ["GameGlass.exe"] if sys.platform.startswith("win") else ["GameGlass.AppImage", "GameGlass*.AppImage"]
    for folder in (home / "Downloads", home / "Applications", home / "Desktop"):
        for pattern in names:
            match = next(iter(sorted(folder.glob(pattern))), None) if folder.is_dir() else None
            if match:
                found.gameglass_path = str(match)
                break
        if found.gameglass_path:
            break
    return found
