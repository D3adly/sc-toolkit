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
    telemetry_enabled: bool = False              # Use telemetry: the 5.0 game data feed (app.telemetry, user.cfg)
    telemetry_passphrase: str = ""               # sent with every feed call; also in our user.cfg block
    sync_enabled: bool = False                   # Sync online (app.sync): needs the live log and a sign-in
    update_check: bool = True                    # look for a new Uplink once a day (app.updater)
    update_prereleases: bool = False             # include beta versions
    changelog_seen: str = ""                     # version whose What's new was last opened
    channel_dirs: str = ""                       # JSON {channel: folder}: every installed channel (may differ in root)

    def channels(self) -> dict[str, str]:
        """Installed channels and their folders: the ones found next to live_dir, plus any recorded
        elsewhere (a PTU on another drive)."""
        try:
            extra = json.loads(self.channel_dirs) if self.channel_dirs else {}
        except ValueError:
            extra = {}
        out = {k: str(v) for k, v in extra.items() if isinstance(k, str) and validate_live_dir(str(v)) is None}
        if self.live_dir and validate_live_dir(self.live_dir) is None:
            out.update(channels_under(Path(self.live_dir).parent))
        return out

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


def _wine_prefixes() -> list[Path]:
    home = Path.home()
    return [home / "Games" / "star-citizen", home / "Games" / "star-citizen-prefix", home / ".wine",
            home / "Games" / "lutris" / "star-citizen"]


def channels_under(root: Path) -> dict[str, str]:
    """The channel folders (with a Data.p4k) inside a StarCitizen folder."""
    from app.channel import CHANNELS, resolve_ci

    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for channel in CHANNELS:
        folder = resolve_ci(root, channel)
        if validate_live_dir(str(folder)) is None:
            out[channel] = str(folder)
    return out


def find_launcher(live_dir: str = "") -> str:
    """The RSI Launcher (Windows), or the script that starts it (Linux), found on its own: the running
    launcher, the usual install folders on every drive; on Linux sc-launch.sh in the game's Wine prefix."""
    if sys.platform.startswith("win"):
        try:
            import psutil

            for proc in psutil.process_iter(["name"]):
                try:
                    if (proc.info["name"] or "").lower() == "rsi launcher.exe":
                        return proc.exe()
                except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                    continue
        except ImportError:
            pass
        import os
        import string

        places = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "rsilauncher"] if os.environ.get("LOCALAPPDATA") else []
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:/")
            if letter in "AB" or not drive.exists():
                continue
            for sub in ("Program Files/Roberts Space Industries", "Program Files (x86)/Roberts Space Industries",
                        "Roberts Space Industries", "Games/Roberts Space Industries"):
                places.append(drive / sub / "RSI Launcher")
        for place in places:
            exe = place / "RSI Launcher.exe"
            if exe.is_file():
                return str(exe)
        return ""
    prefixes = []
    parts = Path(live_dir).parts if live_dir else ()
    if "drive_c" in parts:
        prefixes.append(Path(*parts[:parts.index("drive_c")]))
    prefixes += _wine_prefixes()
    for prefix in prefixes:
        script = prefix / "sc-launch.sh"
        if script.is_file():
            return str(script)
    return ""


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


_LOGGED_CHANNEL = re.compile(
    r"([A-Za-z]:(?:\\\\|\\)[^\"\r\n()]*?StarCitizen(?:\\\\|\\)(LIVE|HOTFIX|PTU|EPTU|TECH-PREVIEW))(?![A-Za-z-])")


def channels_from_rsi_log(log: str) -> dict[str, Path]:
    """Every channel folder the RSI Launcher's log names ("C:\\…\\StarCitizen\\PTU"), newest mention
    wins; Windows paths, so Windows only."""
    if not log:
        return {}
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace")[-2_000_000:]
    except OSError:
        return {}
    out: dict[str, Path] = {}
    for path, channel in _LOGGED_CHANNEL.findall(text):
        out[channel] = Path(path.replace("\\\\", "\\"))
    return out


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
    """Best guesses from the usual places, each found on its own: the game's channel folders (LIVE,
    PTU…, which may sit under different folders) and the RSI Launcher (or a Linux launch script),
    which is often installed somewhere else than the game. Empty fields where nothing was found."""
    found = Settings()
    home = Path.home()
    roots: list[Path] = []            # folders that may hold StarCitizen/<channel>
    channels: dict[str, str] = {}
    running = _live_dir_of_running_game()
    if running:
        roots.append(running.parent)
    if sys.platform.startswith("win"):
        import string

        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:/")
            if letter in "AB" or not drive.exists():
                continue
            for sub in ("Program Files/Roberts Space Industries", "Roberts Space Industries",
                        "Games/Roberts Space Industries", "Games", ""):
                roots.append(drive / sub / "StarCitizen")
        # The RSI Launcher's own log names each channel it installed (a custom library folder too).
        for channel, folder in channels_from_rsi_log(find_rsi_log()).items():
            if validate_live_dir(str(folder)) is None:
                channels.setdefault(channel, str(folder))
    else:
        # LUG Helper's default prefix, then other common Wine managers.
        for prefix in _wine_prefixes():
            roots.append(prefix / "drive_c" / "Program Files" / "Roberts Space Industries" / "StarCitizen")
    for root in roots:
        for channel, folder in channels_under(root).items():
            channels.setdefault(channel, folder)
    if channels:
        found.live_dir = channels.get("LIVE") or next(iter(channels.values()))
        found.channel_dirs = json.dumps(channels)
    found.launch_path = find_launcher(found.live_dir)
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
