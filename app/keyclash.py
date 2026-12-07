"""Which Star Citizen keyboard actions an overlay hotkey would also trigger.

The game's keyboard binds = defaultProfile.xml's `keyboard` inputs (read from Data.p4k through
app.bindings' cache) with the player's own `kb1_…` rebinds from the channel's actionmaps.xml on top.
Settings asks `clashes("Alt+F5")` and shows a warning: the hotkey still works (the overlay grabs it
globally), but the game would see the same press too.

`load()` is slow on the first run after a game patch (it reads Data.p4k): call it off the UI thread.
"""

from __future__ import annotations

import threading
import xml.etree.ElementTree as ET
from pathlib import Path

from app import bindings, channel as channel_mod, settings

_MODS = {"lalt": "Alt", "ralt": "Alt", "lctrl": "Ctrl", "rctrl": "Ctrl", "lshift": "Shift",
         "rshift": "Shift", "lwin": "Meta", "rwin": "Meta"}
# The game's key names -> app.hotkeys' (only keys a hotkey can use matter).
_KEYS = {"insert": "Ins", "home": "Home", "end": "End", "pgup": "PgUp", "pgdn": "PgDown",
         "pause": "Pause", "scrolllock": "ScrollLock", **{f"f{n}": f"F{n}" for n in range(1, 13)}}

_lock = threading.Lock()
_table: dict[str, list[str]] | None = None      # "Alt+F5" -> action labels


def combo(sc_input: str) -> str | None:
    """'f7+lalt' / 'lalt+f7' -> 'Alt+F7'; None for mouse, axes or keys a hotkey can't use."""
    from app.hotkeys import format_combo

    mods, key = set(), None
    for part in sc_input.strip().lower().split("+"):
        if part in _MODS:
            mods.add(_MODS[part])
        elif len(part) == 1 and part.isalnum():
            key = part.upper()
        elif part in _KEYS:
            key = _KEYS[part]
        else:
            return None
    return format_combo(mods, key) if key else None


def build(default_profile: bytes, actionmaps: bytes | None, labels: dict | None = None) -> dict[str, list[str]]:
    """Combo -> labels of the actions bound to it (defaults, then the player's rebinds win)."""
    labels = labels or {}
    per_action: dict[tuple[str, str], str] = {}
    for am in ET.fromstring(default_profile).iter("actionmap"):
        for a in am.findall("action"):
            inp = (a.get("keyboard") or "").strip()
            nested = a.find("keyboard")
            if nested is not None and (nested.get("input") or "").strip():
                inp = nested.get("input").strip()
            if inp:
                per_action[(am.get("name"), a.get("name"))] = inp
    if actionmaps:
        for am in ET.fromstring(actionmaps).iter("actionmap"):
            for a in am.findall("action"):
                for r in a.findall("rebind"):
                    inp = r.get("input") or ""
                    if inp.startswith("kb1_"):
                        per_action[(am.get("name"), a.get("name"))] = inp[4:].strip()
    out: dict[str, list[str]] = {}
    for key, inp in per_action.items():
        c = combo(inp)
        if c:
            name = labels.get(key) or key[1]
            if name not in out.setdefault(c, []):
                out[c].append(name)
    return out


def load() -> dict[str, list[str]]:
    """The table for the current game channel (empty if the game isn't set or can't be read)."""
    global _table
    with _lock:
        if _table is not None:
            return _table
    table: dict[str, list[str]] = {}
    try:
        root = settings.current().game_root
        ch = channel_mod.pick_default_channel(root)
        if root and ch:
            paths = channel_mod.resolve_channel_paths(Path(root), ch)
            raw = bindings._load_from_p4k_cached(paths.channel_root, bindings.DEFAULT_PROFILE_ENTRY,
                                                 "defaultProfile.xml")
            if raw:
                game = bindings.load_game_data(paths.channel_root)
                labels = {k: a.label for k, a in game.actions.items() if a.listed}
                amap = channel_mod.resolve_ci(paths.profile_dir, "actionmaps.xml")
                table = build(raw, amap.read_bytes() if amap.is_file() else None, labels)
    except (OSError, ET.ParseError, ValueError):
        table = {}
    with _lock:
        _table = table
    return table


def forget() -> None:
    global _table
    with _lock:
        _table = None


def loaded() -> dict[str, list[str]] | None:
    with _lock:
        return _table


def clashes(hotkey: str) -> list[str]:
    """Action labels the game binds to `hotkey` ('Alt+F5'); [] if none or not loaded yet."""
    return list((loaded() or {}).get(hotkey, []))
