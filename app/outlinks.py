"""Links out to the specialist sites, for the one thing on screen (the website's links.ts has the
same formats; checked 2026-11-30). We point to them rather than copy what they do better."""

import re
from urllib.parse import quote


def uex_slug(name: str) -> str:
    """UEX's commodity slug: "Agricium (Ore)" -> "agricium-ore"."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def scmdb_mission(contract_id: str) -> str:
    """SCMDB opens a mission by the game's contract GUID (our contracts' "id")."""
    return f"https://scmdb.net/?g={quote(contract_id)}"


def spviewer_ship(class_id: str) -> str:
    return f"https://www.spviewer.eu/performance?ship={quote(class_id)}"


def uex_commodity(name: str) -> str:
    return f"https://uexcorp.space/commodities/info/name/{uex_slug(name)}"


def uex_item(name: str) -> str:
    return f"https://uexcorp.space/items/info?name={quote(name)}"
