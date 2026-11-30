"""Star Citizen channel (LIVE/PTU/EPTU/TECH-PREVIEW) detection.

The on-disk casing of RSI's own directory names (USER/Client/0/Controls/
Mappings vs. user/client/0/controls/mappings) has been inconsistent across
game builds, so every path component is resolved case-insensitively against
whatever actually exists on disk instead of a hardcoded case.
"""

from dataclasses import dataclass
from pathlib import Path

CHANNELS = ["LIVE", "HOTFIX", "PTU", "EPTU", "TECH-PREVIEW"]
# Channels that play in the same persistent universe: HOTFIX runs another build of LIVE with the
# same characters, items and blueprints. Their stats are synced online and their blueprints count
# as owned ("" = a log with no channel folder, treated as LIVE).
PERSISTENT_CHANNELS = ("LIVE", "HOTFIX", "")


def resolve_ci(base: Path, *components: str) -> Path:
    cur = base
    for comp in components:
        direct = cur / comp
        if direct.is_dir():
            cur = direct
            continue
        match = None
        if cur.is_dir():
            lowered = comp.lower()
            for entry in cur.iterdir():
                if entry.is_dir() and entry.name.lower() == lowered:
                    match = entry
                    break
        cur = match if match is not None else direct
    return cur


@dataclass(frozen=True)
class ChannelPaths:
    channel: str
    channel_root: Path
    mappings_dir: Path
    profile_dir: Path


def detect_channels(game_root: Path | None) -> list[str]:
    """Channel folders present under the StarCitizen folder (the parent of
    the LIVE folder chosen in settings).
    """
    if game_root is None:
        return []
    base = game_root
    if not base.is_dir():
        return []
    found = []
    elsewhere = _recorded(game_root)
    for name in CHANNELS:
        if resolve_ci(base, name).is_dir() or name in elsewhere:
            found.append(name)
    return found


def _recorded(game_root: Path) -> dict[str, str]:
    """Channels the settings recorded in another folder (a PTU on another drive), for the game
    folder the settings point at."""
    from app import settings

    current = settings.current()
    if current.game_root is None or Path(current.game_root) != Path(game_root):
        return {}
    return current.channels()


def pick_default_channel(game_root: Path | None) -> str | None:
    found = detect_channels(game_root)
    if not found:
        return None
    if "LIVE" in found:
        return "LIVE"
    return found[0]


def resolve_channel_paths(game_root: Path, channel: str) -> ChannelPaths:
    channel_root = resolve_ci(game_root, channel)
    if not channel_root.is_dir():
        elsewhere = _recorded(game_root).get(channel)
        if elsewhere:
            channel_root = Path(elsewhere)
    user_dir = resolve_ci(channel_root, "user", "client", "0")
    mappings_dir = resolve_ci(user_dir, "controls", "mappings")
    profile_dir = resolve_ci(user_dir, "Profiles", "default")
    return ChannelPaths(
        channel=channel,
        channel_root=channel_root,
        mappings_dir=mappings_dir,
        profile_dir=profile_dir,
    )
