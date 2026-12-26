"""Mission Database: every mission (contract) in the game files, the website's
design (sc-toolbox.com/missions): one filter bar (kind of mission, Contractor
& rank, System, Rewards, More), cards or a table. A mission's details are a
page of their own on a card, with "← All missions" at its top left like the
other tools' detail pages.

Launcher extra: "Blueprints you don't have" works without signing in: the
blueprints you received come from your own Game.logs (LIVE), plus the online
collection when Sync is on.

Data: app.contracts via app.datahub (built once per game version).
"""

from __future__ import annotations

import html
import re
import threading
import traceback
from math import ceil
from urllib.parse import quote

from PySide6.QtCore import QByteArray, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QIntValidator, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.channel import PERSISTENT_CHANNELS
from app import channel as channel_mod, contracts as contracts_mod, datahub, gamelog, osutil, portal, settings
from app.theme import PALETTE, hue as hue_colour
from app.ui import kit
from app.ui.kit import label
from app.ui.widgets import Elided

WEB_URL = "https://sc-toolbox.com/missions"
PAGE = 60                      # cards shown before "Show more"
CARD_MIN_WIDTH = 300
CARD_HEIGHT = 150
MENU_COLUMN = 250              # a dropdown's column width; long lists flow into more columns
MENU_ROWS = 14                 # rows per column before a list flows into the next one
BLUEPRINT_CHANNELS = PERSISTENT_CHANNELS   # LIVE and HOTFIX share one universe
STAR_SYSTEMS = ("Stanton", "Pyro", "Nyx")      # "systems" in the data also holds some places

# Limited-time events, by the generator or sub-generator ("handler") their
# missions come from (the website's MissionsDataset.EVENTS). The game files
# don't say whether an event is running, so they're hidden until picked.
EVENTS = {
    "generator:CleanAir": "CleanAir",
    "generator:VisitingIasi": "RSI Discovery Month",
    "handler:ORS": "Orison Relief (ORS)",
    "handler:RoX": "Reign of Xenothreat",
}

# Kinds of mission (mission_hue), in this order; anything else is "Other".
KINDS = [("combat", "Combat"), ("hauling", "Hauling"), ("industry", "Mining & salvage"),
         ("search", "Investigation"), ("trade", "Collecting"), ("racing", "Racing"), ("other", "Other")]

# The website's MissionKindIcon (24×24, stroked).
KIND_SVG = {
    "all": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
           '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "combat": '<circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
    "hauling": '<path d="M3 7.5l9-4.5 9 4.5-9 4.5z"/><path d="M3 7.5v9l9 4.5 9-4.5v-9M12 12v9"/>',
    "industry": '<path d="M3 20l6-13 4 7 2-3 6 9z"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l6 6"/>',
    "racing": '<path d="M5 21V4M5 4h13l-3 4 3 4H5"/>',
    "trade": '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    "other": '<path d="M12 3l2.6 5.6 6 .7-4.5 4 1.3 6-5.4-3.1-5.4 3.1 1.3-6-4.5-4 6-.7z"/>',
}

SORTS = [
    ("Name", "title"),
    ("aUEC", "pay"),
    ("Rep", "rep"),
    ("Guild rep", "guild_rep"),
    ("Blueprints", "blueprints"),
    ("Blueprints you don't have", "missing"),
    ("Item rewards", "items"),
    ("Rank", "rank"),
    ("Quickest", "time"),
    ("Easiest", "difficulty"),
    ("Contractor", "contractor"),
    ("System", "system"),
]
SORT_DESC = {"pay", "rep", "guild_rep", "blueprints", "missing", "items"}

# The table's columns: (heading, sort key or None)
COLUMNS = [("Mission", "title"), ("Contractor", "contractor"), ("System", "system"), ("Type", None), ("Rank", "rank"),
           ("aUEC", "pay"), ("Rep", "rep"), ("Guild rep", "guild_rep"), ("Blueprints", "blueprints"), ("Items", "items")]
NUMERIC = {"pay", "rep", "guild_rep", "blueprints", "items"}

DIFFICULTIES = [("Any difficulty", 7)] + [(f"Difficulty up to {n}", n) for n in range(2, 7)]

# Yes / no / either filters: (key, label, test, menu group)
TRIS = [
    ("missing", "Blueprints you don't have", lambda m: m["missing"] > 0, "pays"),
    ("bp", "Blueprints", lambda m: bool(m["bp_items"]), "pays"),
    ("fixed", "Fixed pay", lambda m: m["payout"] is not None, "pays"),
    ("items", "Items (scrip, ships…)", lambda m: bool(m["items"]), "pays"),
    ("illegal", "Illegal", lambda m: m["illegal"], "taking"),
    ("once", "Once only", lambda m: m["once_only"], "taking"),
    ("chain", "Part of a chain", lambda m: m["chain"] > 0, "taking"),
    ("crimestat", "Needs CrimeStat", lambda m: m["crimestat"], "taking"),
    ("ship", "Ship combat", lambda m: "ship" in m["combat"], "work"),
    ("fps", "On-foot combat", lambda m: "fps" in m["combat"], "work"),
    ("cargo", "Cargo", lambda m: m["scu"] > 0, "work"),
]
TRI_TEST = {key: test for key, _l, test, _g in TRIS}
TRI_LABEL = {key: text for key, text, _t, _g in TRIS}


def mission_hue(kind: str) -> str | None:
    """A mission type's category hue, by the words the game's types use
    (the website's missionHue)."""
    t = (kind or "").lower()
    for pattern, hue in ((r"mercenary|bounty|priority|security|assassin", "combat"),
                         (r"haul|deliver|courier|cargo", "hauling"),
                         (r"mining|salvage|refuel|maintenance", "industry"),
                         (r"investigation|missing|search|recover", "search"),
                         (r"racing", "racing"), (r"wikelo|collection|trade|battaglia", "trade"),
                         (r"event", "event")):
        if re.search(pattern, t):
            return hue
    return None


def kind_of(mission_type: str) -> str:
    hue = mission_hue(mission_type)
    return hue if hue and hue != "event" else "other"


def kind_colour(kind: str) -> str:
    return PALETTE["text_secondary"] if kind in ("all", "other") else hue_colour(kind)


_icons: dict[tuple[str, str, int], QPixmap] = {}


def kind_icon(kind: str, colour: str | None = None, size: int = 20) -> QPixmap:
    colour = colour or kind_colour(kind)
    key = (kind, colour, size)
    if key not in _icons:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
               f'stroke="{colour}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
               f'{KIND_SVG.get(kind, KIND_SVG["other"])}</svg>')
        pm = QPixmap(size * 2, size * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        QSvgRenderer(QByteArray(svg.encode())).render(p)
        p.end()
        pm.setDevicePixelRatio(2)
        _icons[key] = pm
    return _icons[key]


def money(n) -> str:
    return f"{n:,}"


def signed_auec(n: int) -> str:
    """"−1,000" for a buy-in."""
    return f"−{-n:,}" if n < 0 else f"{n:,}"


def _minutes(value) -> str:
    if not value:
        return "—"
    value = round(value)
    return f"{value // 60} h {value % 60:02d} min" if value >= 60 else f"{value} min"


def _duration(minutes: float) -> str:
    if minutes >= 120:
        hours = minutes / 60
        return f"{hours:.0f} h" if not minutes % 60 else f"{hours:.1f} h"
    return f"{minutes:g} min"


def _scu(low, high) -> str:
    low, high = low or 0, high or 0
    return f"{low:g}–{high:g}" if high > low else f"{max(low, high):g}"


def _summary(c: dict, owned: set[str], added: dict[str, str]) -> dict:
    """One contract as the view needs it (computed once per load)."""
    items = sorted({n for pool in c.get("blueprints") or [] for n in pool.get("items") or []})
    levels = [d.get("level") or 0 for d in (c.get("difficulty_detail") or {}).values() if d.get("level")]
    cargo = c.get("cargo") or []
    event = EVENTS.get(f"generator:{c.get('generator')}") or EVENTS.get(f"handler:{c.get('handler')}")
    paid = c["payout"]["amount"] if (c.get("payout") or {}).get("currency") == "aUEC" else c.get("payout_estimate")
    have = sum(1 for n in items if contracts_mod.blueprint_key(n) in owned)
    m = {
        "c": c,
        "id": c.get("id") or "",
        "title": c.get("title") or c.get("debug") or "Untitled",
        "contractor": c.get("contractor") or c.get("faction") or "",
        "type": c.get("type") or "",
        "kind": kind_of(c.get("type") or ""),
        "systems": c.get("star_systems") or [x for x in c.get("systems") or [] if x in STAR_SYSTEMS],
        "places": c.get("places") or [],
        "faction": c.get("faction") or "",
        "rank_index": c.get("rank_index"),
        "added": added.get(c.get("id"), ""),
        "illegal": bool(c.get("illegal")),
        "rep": c.get("rep"),
        # The game works the rep out when it offers the mission (no amount in the files).
        "rep_calculated": bool(c.get("rep_calculated")),
        "rank": c.get("rank") or "",
        # 5.0 guilds: the rank in the contract's guild, needed on top of the contractor's rank
        "guild": c.get("guild") or "",
        "guild_rank": next((r["rank"] for r in c.get("requirements") or [] if r.get("guild")), ""),
        "guild_rep": c.get("guild_rep"),
        "minutes": c.get("est_minutes"),
        "payout": c.get("payout"),
        # aUEC: fixed, else the calculated estimate; a claim that only costs: minus its buy-in.
        "pay": paid if paid is not None else (-c["buy_in"] if c.get("buy_in") else None),
        "items": c.get("items") or [],
        # What it asks you to bring: lines of alternatives (Wikelo's recipes, gathering jobs).
        "hand_in": c.get("hand_in") or [],
        "combat": c.get("combat") or [],
        "scu": sum(max(x.get("min_scu") or 0, x.get("max_scu") or 0) for x in cargo),
        "once_only": bool(c.get("once_only")),
        "chain": int(c.get("needs_completed") or 0),
        "crimestat": bool(c.get("crimestat")),
        "event": event,
        "difficulty": round(sum(levels) / len(levels) * 2) / 2 if levels else None,
        "max_difficulty": max(levels) if levels else None,
        "bp_items": items,
        "owned": have,
        "missing": len(items) - have,
    }
    resources = [(x.get("resource") or "").replace("[!]", "").strip() for x in cargo]
    wants = [o.get("name") or "" for line in m["hand_in"] for o in line]
    m["text"] = " ".join([m["title"], m["contractor"], m["faction"], m["guild"], m["type"], *items, *resources,
                          *(i.get("name") or "" for i in m["items"]), *wants]).lower()
    return m


def _pays_in_items(c: dict) -> bool:
    """No aUEC at all (Wikelo's trades): no fixed or calculated pay, but items."""
    return not c.get("calculated_payout") and not c.get("payout") and bool(c.get("items"))


def item_label(item: dict) -> str:
    """"2 × MG Scrip"; one of a kind is just its name."""
    n = item.get("amount") or 1
    return f"{n} × {item.get('name', '')}" if n > 1 else item.get("name", "")


# -- where an item leads: sc-toolbox.com's ship and blueprint pages, UEX's marketplace ----------

def ship_url(cls: str) -> str:
    return f"{portal.service_url()}/ships?open=cls:{quote(cls)}"


def blueprints_url(name: str) -> str:
    return f"{portal.service_url()}/blueprints?q={quote(name)}"


def uex_selling_url(name: str) -> str:
    """Players selling it on UEX, cheapest first (the filters UEX's own WTS and sort buttons set)."""
    return f"https://uexcorp.space/marketplace/home/?search={quote(name)}&operation=sell&sort=price_asc"


class _OwnedLoader(QObject):
    """The blueprints you received on LIVE, from every Game.log on disk."""

    loaded = Signal(object)

    def run(self) -> None:
        def work():
            owned: set[str] = set()
            try:
                for e in gamelog.read_history(settings.current().game_root, ["blueprint"]):
                    if e.channel.upper() in BLUEPRINT_CHANNELS:
                        owned.add(contracts_mod.blueprint_key(e.data.get("name", "")))
            except Exception:
                traceback.print_exc()
            from app import owned as owned_mod

            owned |= owned_mod.online_owned()       # Sync online: the website's collection too
            self.loaded.emit(owned)
        threading.Thread(target=work, daemon=True).start()


# -- dropdown menus -----------------------------------------------------------------------

class _Popup(QFrame):
    """A dropdown's panel: everything visible at once (lists flow into columns, never scroll)."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("MsPopup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(22)
        lay.setAlignment(Qt.AlignTop)


class _MenuButton(QPushButton):
    """A filter dropdown ("System ▾"); build(popup) fills the panel each time it opens."""

    def __init__(self, text: str, build, parent=None):
        super().__init__(parent, objectName="MsMenuButton")
        self.base, self.build = text, build
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.open)
        self.set_count(0)

    def set_count(self, n: int) -> None:
        self.setText(f"{self.base}  ·  {n}   ▾" if n else f"{self.base}   ▾")
        self.setProperty("set", n > 0)
        kit.repolish(self)

    def open(self) -> None:
        pop = _Popup(self.window())
        self.build(pop.layout())
        pop.adjustSize()
        win = self.window()
        below = self.mapToGlobal(QPoint(0, self.height() + 6))
        left = win.mapToGlobal(QPoint(0, 0)).x() + 12
        right = win.mapToGlobal(QPoint(win.width(), 0)).x() - 12
        x = max(left, min(below.x(), right - pop.width()))
        pop.move(x, below.y())
        pop.show()


def _group(title: str, *widgets) -> QWidget:
    """A titled block inside a dropdown."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    if title:
        v.addWidget(kit.caps(title))
    for x in widgets:
        if isinstance(x, QWidget):
            v.addWidget(x)
        else:
            v.addLayout(x)
    v.addStretch(1)
    return w


def _flow(rows: list[QWidget], per_column: int = MENU_ROWS) -> QWidget:
    """Rows top to bottom, then on into the next column: no scrolling inside a menu."""
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(10)
    g.setVerticalSpacing(1)
    per = max(per_column, ceil(len(rows) / 4)) if rows else 1
    for i, row in enumerate(rows):
        row.setFixedWidth(MENU_COLUMN)
        g.addWidget(row, i % per, i // per)
    g.setRowStretch(per, 1)
    return w


class _Pick(QPushButton):
    """A checkbox row: name and how many missions it has."""

    def __init__(self, text: str, count: int | None, on: bool, slot, colour: str | None = None, parent=None):
        super().__init__(parent, objectName="PickRow")
        self.setMinimumWidth(MENU_COLUMN - 30)
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(8)
        self.box = QLabel("✓" if on else "", objectName="PickBox", alignment=Qt.AlignCenter)
        self.box.setFixedSize(14, 14)
        row.addWidget(self.box)
        if colour:
            row.addWidget(kit.Dot(colour, 7))
        self.name = label(text, "PickName")
        row.addWidget(self.name, stretch=1)
        if count is not None:
            row.addWidget(label(f"{count:,}", "PickCount"))
        for w in self.findChildren(QWidget):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._sync(on)
        self.toggled.connect(self._sync)
        self.clicked.connect(lambda: slot(self.isChecked()))

    def _sync(self, on: bool) -> None:
        self.box.setText("✓" if on else "")
        for w in (self.box, self.name):
            w.setProperty("on", on)
            kit.repolish(w)


class _Tri(QPushButton):
    """A yes / no / either filter: click for "only these", again for "without them", again to drop it."""

    def __init__(self, text: str, state: bool | None, slot, parent=None):
        super().__init__(parent, objectName="PickRow")
        self.setMinimumWidth(MENU_COLUMN - 30)
        self.setCursor(Qt.PointingHandCursor)
        self.state, self.slot = state, slot
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(8)
        self.box = QLabel(objectName="PickBox", alignment=Qt.AlignCenter)
        self.box.setFixedSize(14, 14)
        row.addWidget(self.box)
        self.name = label(text, "PickName")
        row.addWidget(self.name, stretch=1)
        self.hint = label("", "PickCount")
        row.addWidget(self.hint)
        for w in self.findChildren(QWidget):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setToolTip("Click: only these · again: without them · again: either")
        self.clicked.connect(self._next)
        self._sync()

    def _next(self) -> None:
        self.state = {None: True, True: False, False: None}[self.state]
        self._sync()
        self.slot(self.state)

    def _sync(self) -> None:
        self.box.setText({True: "✓", False: "✕", None: ""}[self.state])
        self.hint.setText({True: "only", False: "without", None: ""}[self.state])
        self.box.setProperty("on", self.state is True)
        self.box.setProperty("no", self.state is False)
        self.name.setProperty("on", self.state is not None)
        for w in (self.box, self.name):
            kit.repolish(w)


def _number_input(placeholder: str, value: int | None, slot, width: int = 104) -> QLineEdit:
    edit = QLineEdit(objectName="SearchField")
    edit.setPlaceholderText(placeholder)
    edit.setValidator(QIntValidator(0, 10 ** 9, edit))
    edit.setFixedWidth(width)
    if value is not None:
        edit.setText(str(value))
    edit.textChanged.connect(lambda t: slot(int(t) if t.strip().isdigit() else None))
    return edit


def _pair(*widgets) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


# -- cards ------------------------------------------------------------------------

def _rep_text(m: dict) -> str:
    """Rep with the contractor; "Varies" when the game works it out on offer."""
    return f"+{m['rep']:,}" if m["rep"] else "Varies" if m["rep_calculated"] else "—"


def _rank_line(m: dict) -> str:
    """The rank it needs: the contractor's, and (5.0 career boards) its guild's too."""
    own = m["rank"] or ("" if m["guild_rank"] else "Any rank")
    return f"{own + ' · ' if own else ''}Guild {m['guild_rank']}" if m["guild_rank"] else own


class MissionCard(QFrame):
    clicked = Signal(object)

    def __init__(self, m: dict, note: tuple[str, str] | None, selected: bool, owned_known: bool, parent=None):
        super().__init__(parent, objectName="MissionCard")
        self.m = m
        self.setProperty("selected", selected)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(CARD_HEIGHT)
        self.setMinimumWidth(CARD_MIN_WIDTH - 20)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 11)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(kind_icon(m["kind"], size=18))
        ic.setFixedWidth(20)
        head.addWidget(ic, alignment=Qt.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(Elided(m["title"], "CardTitle", m["title"]))
        who = m["contractor"] or "Unlisted contractor"
        names.addWidget(label(html.escape(who) + (f' <span style="color:{PALETTE["warning"]}">· Illegal</span>'
                                                   if m["illegal"] else ""), "MsWho", rich=True))
        head.addLayout(names, stretch=1)
        v.addLayout(head)

        stats = QHBoxLayout()
        stats.setSpacing(0)
        pay = m["pay"]
        if m["bp_items"]:
            n = len(m["bp_items"])
            bps = (f'<span style="color:{PALETTE["success"]}">{m["owned"]}</span> / {n}' if owned_known else str(n))
        else:
            bps = "—"
        for caption, value, name in (
                ("aUEC", signed_auec(pay) if pay is not None else "—",
                 "MsCost" if (pay or 0) < 0 else ("StatSmall" if pay is not None else "MutedText")),
                ("Rep", _rep_text(m) + (f' <span style="color:{PALETTE["text_muted"]};font-weight:400">'
                                        f'+{m["guild_rep"]:,} guild</span>' if m["guild_rep"] else ""),
                 "StatSmall" if m["rep"] else "MutedText"),
                ("Blueprints", bps, "StatSmall" if m["bp_items"] else "MutedText")):
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(kit.caps(caption))
            col.addWidget(label(value, name, rich=True))
            stats.addLayout(col, stretch=1)
        v.addLayout(stats)
        if note:  # (text, style): why a search found it, else the items it pays
            v.addWidget(Elided(note[0], note[1]))
        v.addStretch(1)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        rank = Elided(_rank_line(m), "MutedText")
        if m["guild_rank"]:
            rank.setToolTip(f"{m['rank'] or 'Any rank'} with {m['contractor']}, and {m['guild_rank']} in the {m['guild']}")
        foot.addWidget(rank, stretch=1)
        systems = " · ".join(f'<span style="color:{hue_colour(s)}">{s}</span>' for s in m["systems"][:3])
        foot.addWidget(label(systems or "Anywhere", "MutedText", rich=True))
        v.addLayout(foot)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.m)
        super().mouseReleaseEvent(event)


# -- the details panel --------------------------------------------------------------------

def _link(text: str, slot, tip: str = "") -> QPushButton:
    b = QPushButton(text, objectName="MsTextLink")
    b.setCursor(Qt.PointingHandCursor)
    b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(slot)
    return b


class _Facts(QGridLayout):
    """Key / value rows (the website's <dl>)."""

    def __init__(self):
        super().__init__()
        self.setHorizontalSpacing(14)
        self.setVerticalSpacing(7)
        self.setColumnMinimumWidth(0, 120)
        self.setColumnStretch(1, 1)

    def add(self, key: str, value) -> None:
        row = self.rowCount()
        self.addWidget(label(key, "MutedText"), row, 0, Qt.AlignTop)
        if isinstance(value, str):
            value = label(html.escape(value).replace("\n", "<br>"), "BodyText", wrap=True, rich=True)
        if not isinstance(value, QWidget):
            value = _box(value)
        value.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.addWidget(value, row, 1)


def _lines(*widgets) -> QWidget:
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(3)
    for w in widgets:
        if isinstance(w, QLabel):
            v.addWidget(w)
        elif isinstance(w, QWidget):
            v.addWidget(w, alignment=Qt.AlignLeft)
        else:
            v.addLayout(w)
    return box


def _box(layout) -> QWidget:
    box = QWidget()
    layout.setContentsMargins(0, 0, 0, 0)
    box.setLayout(layout)
    return box


_TOKEN_RE = re.compile(r"(\[[^\]\n]{1,40}\])")


def _with_tokens(text: str) -> str:
    """Rich text with the game's [Placeholders] marked."""
    parts = []
    for part in _TOKEN_RE.split(text):
        if _TOKEN_RE.fullmatch(part):
            parts.append(f'<span style="color:{PALETTE["info"]}">{html.escape(part)}</span>')
        else:
            parts.append(html.escape(part))
    return "".join(parts).replace("\n", "<br>")


class _DetailPage(QWidget):
    """One mission in full: the website's slide-out (MissionDetailDialog)."""

    def __init__(self, m: dict, view: "MissionsView", all_needs: bool = False, brief_open: bool = False,
                 back_to: str = ""):
        super().__init__()
        self.m, self.view = m, view
        c = m["c"]
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 14, 22, 22)
        v.setSpacing(10)
        back = QPushButton(f"←  Back to {back_to}" if back_to else "←  All missions", objectName="LoBack")
        back.setCursor(Qt.PointingHandCursor)
        back.setToolTip("Back (Esc)")
        back.clicked.connect(view._go_back)
        v.addWidget(back, alignment=Qt.AlignLeft)

        # head
        offered = (f"{m['contractor']} ({m['faction']})" if m["faction"] and m["faction"] != m["contractor"]
                   else m["contractor"] or m["faction"] or "—")
        eyebrow = html.escape(f"{m['type'] or 'Mission'} · {offered}".upper())
        if m["illegal"]:
            eyebrow += f' <span style="color:{PALETTE["warning"]}">· ILLEGAL</span>'
        v.addWidget(label(eyebrow, "MsEyebrow", wrap=True, rich=True))
        v.addWidget(label(_with_tokens(m["title"]), "DetailTitle", wrap=True, rich=True))
        regions = [re.sub(r"^Region([A-Z])$", r"Region \1", s) for s in c.get("systems") or []
                   if re.fullmatch(r"Region[A-Z]", s)]
        where = (", ".join(m["systems"]) or "Any system") + (f", {', '.join(regions)}" if regions else "")
        if m["places"]:
            where += f" · around {', '.join(m['places'])}"
        v.addWidget(label(where, "BodyText", wrap=True))
        flags = [f"{m['event']} event" if m["event"] else "", "Once only" if m["once_only"] else "",
                 "Part of a chain" if m["chain"] else "", "Older mission" if c.get("legacy") else ""]
        if any(flags):
            v.addWidget(label(" · ".join(f for f in flags if f), "MsFlags"))

        # KPIs
        kpis = QHBoxLayout()
        kpis.setSpacing(8)
        pay = m["pay"]
        if m["payout"]:
            pay_kind = ("fixed" if m["payout"].get("currency") == "aUEC"
                        else f"{money(m['payout']['amount'])} {m['payout'].get('currency')}")
        elif c.get("payout_estimate"):
            pay_kind = "the game’s calculation"
        else:
            pay_kind = ("buy-in: you pay to take it" if c.get("buy_in") else
                        "pays in items" if _pays_in_items(c) else "set when offered")
        ladder = c.get("rank_ladder") if c.get("rank_ladder") not in (None, "", "Standing") else ""
        deadline = c.get("deadline_minutes")
        for caption, value, sub, state in (
                ("aUEC", signed_auec(pay) if pay is not None else "—", pay_kind,
                 "cost" if (pay or 0) < 0 else ("muted" if pay is None else "")),
                ("Rep", _rep_text(m),
                 f"+{m['guild_rep']:,} guild rep" if m["guild_rep"] else m["contractor"] or m["faction"],
                 "" if m["rep"] else "muted"),
                ("Rank", m["rank"] or "Anyone",
                 f"and Guild {m['guild_rank']}" if m["guild_rank"] else
                 f"up to {c['max_rank']}" if c.get("max_rank") else ladder, "text"),
                ("Time", f"{round(m['minutes'])} min" if m["minutes"] else "—",
                 f"{deadline:,.0f} min limit" if deadline else "the game’s estimate",
                 "" if m["minutes"] else "muted")):
            box = QFrame(objectName="MsKpi")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(12, 9, 12, 10)
            bv.setSpacing(2)
            bv.addWidget(kit.caps(caption))
            val = label(value, "MsKpiValue")
            val.setProperty("state", state)
            bv.addWidget(val)
            bv.addWidget(label(sub, "MutedText", wrap=True))
            bv.addStretch(1)
            kpis.addWidget(box, stretch=1)
        v.addLayout(kpis)

        self._blueprints(v)
        self._pay(v, pay)
        self._hand_in(v)
        self._taking(v, offered, where, all_needs)
        self._work(v)
        if c.get("description"):
            self._section(v, "Briefing")
            text = c["description"]
            short = text if brief_open or len(text) <= 420 else text[:400].rsplit(" ", 1)[0] + "…"
            v.addWidget(label(_with_tokens(short), "BodyText", wrap=True, rich=True))
            if short != text:
                v.addWidget(_link("Read all", lambda: view._show_detail(m, all_needs=all_needs, brief_open=True,
                                                                        push=False)), alignment=Qt.AlignLeft)
            if _TOKEN_RE.search(text):
                v.addWidget(label(f'Words in <span style="color:{PALETTE["info"]}">[brackets]</span> are filled '
                                  "in by the game when it offers the mission.", "MutedText", wrap=True, rich=True))
        v.addStretch(1)

    @staticmethod
    def _section(v: QVBoxLayout, title: str, sub: str = "") -> None:
        v.addSpacing(6)
        line = QFrame(objectName="Divider")
        line.setFrameShape(QFrame.HLine)
        v.addWidget(line)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(kit.caps(title))
        if sub:
            head.addWidget(label(sub, "MutedText"))
        head.addStretch(1)
        v.addLayout(head)

    def _blueprints(self, v: QVBoxLayout) -> None:
        pools = [p for p in self.m["c"].get("blueprints") or [] if p.get("items")]
        if not pools:
            return
        owned = self.view.owned
        total = sum(len(p["items"]) for p in pools)
        have = sum(1 for p in pools for n in p["items"]
                   if owned is not None and contracts_mod.blueprint_key(n) in owned)
        sub = f"{len(pools)} {'pool' if len(pools) == 1 else 'pools'} · one roll each"
        if owned is not None:
            sub += f" · {have} of {total} you have"
        self._section(v, "Blueprints", sub)
        for i, pool in enumerate(pools, 1):
            chance = pool.get("chance")
            n = len(pool["items"])
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(label(f"Pool {i}", "StrongText"))
            head.addWidget(label(f"pays one of these {n}" if chance is None
                                 else f"{chance:.0%} chance to pay one of these {n}", "MutedText"))
            head.addStretch(1)
            v.addLayout(head)
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(3)
            per = ceil(n / 2) if n > 6 else n
            for j, name in enumerate(sorted(pool["items"], key=str.lower)):
                got = owned is not None and contracts_mod.blueprint_key(name) in owned
                row = QHBoxLayout()
                row.setSpacing(8)
                box = QLabel("✓" if got else "", objectName="PickBox", alignment=Qt.AlignCenter)
                box.setFixedSize(14, 14)
                box.setProperty("on", got)
                row.addWidget(box)
                row.addWidget(label(name, "BodyText" if not got else "StrongText", wrap=True), stretch=1)
                grid.addLayout(row, j % per, j // per)
            v.addLayout(grid)
        if owned is not None:
            v.addWidget(label("✓ = you have it: from your game logs, plus your online collection when Sync is on.",
                              "MutedText", wrap=True))

    def _variants(self) -> list[dict]:
        """The same mission at other ranks (same title, contractor, type and systems)."""
        m = self.m
        same = [x for x in self.view.missions
                if x is not m and x["title"] == m["title"] and x["contractor"] == m["contractor"]
                and x["type"] == m["type"] and x["systems"] == m["systems"]]
        if not same:
            return []
        seen, out = set(), []
        for x in sorted([m] + same, key=lambda x: (x["rank_index"] if x["rank_index"] is not None else -1,
                                                    x["pay"] or 0)):
            key = (x["rank"], x["pay"], x["rep"])
            if key in seen:
                continue
            seen.add(key)
            if x is not m:
                out.append(x)
        return out

    def _pay(self, v: QVBoxLayout, pay) -> None:
        c, m = self.m["c"], self.m
        self._section(v, "Pay")
        f = _Facts()
        if m["payout"]:
            f.add("aUEC", f"{money(m['payout']['amount'])} {m['payout'].get('currency', 'aUEC')}, fixed")
        elif c.get("payout_estimate"):
            f.add("aUEC", f"{money(c['payout_estimate'])}: the game’s calculation from the mission’s time and "
                          "difficulty. The offer can differ by a step of 250, or more for big cargo hauls.")
        elif c.get("buy_in"):
            f.add("aUEC", f"None: you pay {money(c['buy_in'])} aUEC for the claim and keep what you salvage")
        elif _pays_in_items(c):
            f.add("aUEC", "None: it pays in items")
        else:
            f.add("aUEC", "Set by the game when it offers the mission")
        variants = self._variants()
        if variants:
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(3)
            for r, x in enumerate(variants):
                grid.addWidget(_link(x["rank"] or "Any rank", lambda _c=False, x=x: self.view._show_detail(x)), r, 0)
                grid.addWidget(label(f"{signed_auec(x['pay'])} aUEC" if x["pay"] is not None else "—",
                                     "BodyText"), r, 1, Qt.AlignRight)
                grid.addWidget(label(f"+{x['rep']:,} rep" if x["rep"] else "", "MutedText"), r, 2)
                grid.addWidget(label(f"{round(x['minutes'])} min" if x["minutes"] else "", "MutedText"), r, 3)
            grid.setColumnStretch(4, 1)
            f.add("At other ranks", _box(grid))
        bands = c.get("partial_bands") or []
        if bands:
            rows = [label(f"{b['min']}–{b['max']} % done pays {round(b['multiplier'] * 100)} %", "BodyText")
                    for b in bands if b.get("multiplier")]
            if any(not b.get("multiplier") for b in bands):
                rows.append(label("Less pays nothing", "MutedText"))
            f.add("Partly done", _lines(*rows))
        elif c.get("partial_payout"):
            f.add("Partly done", "Pays part of the reward")
        if c.get("buy_in") and pay is not None and pay > 0:
            f.add("Buy-in", f"{money(c['buy_in'])} aUEC to take it")
        if m["items"]:
            f.add("Items", _lines(*(self._item_row(i) for i in m["items"])))
        f.add("Reputation", _rep_rewards_text(m, c))
        v.addLayout(f)

    def _item_row(self, item: dict) -> QHBoxLayout:
        """An item it pays: its ship or blueprint page on sc-toolbox.com when it has one."""
        row = QHBoxLayout()
        row.setSpacing(6)
        n, name = item.get("amount") or 1, item.get("name", "")
        row.addWidget(label(f"{n} ×", "MutedText"))
        if item.get("vehicle") and item.get("class"):
            row.addWidget(_link(name + "  ↗", lambda _c=False, u=ship_url(item["class"]): osutil.open_url(u),
                                "The ship on sc-toolbox.com"))
        elif self.view.craftable(name):
            row.addWidget(_link(name + "  ↗", lambda _c=False, u=blueprints_url(name): osutil.open_url(u),
                                "Its blueprint on sc-toolbox.com"))
        else:
            row.addWidget(label(name, "BodyText"))
        row.addStretch(1)
        return row

    def _hand_in(self, v: QVBoxLayout) -> None:
        """What it asks you to bring (Wikelo's recipes): each item with where to get it."""
        lines = self.m["hand_in"]
        if not lines:
            return
        self._section(v, "Wikelo wants" if self.m["contractor"] == "Wikelo" else "Bring",
                      "everything listed; where a line has options, any one of them")
        for line in lines:
            row = QHBoxLayout()
            row.setSpacing(6)
            for j, o in enumerate(line):
                if j:
                    row.addWidget(label("or", "MutedText"))
                row.addWidget(label(f"{o.get('amount') or 1}{'+' if o.get('or_more') else ''} ×", "MutedText"))
                row.addWidget(label(o.get("name", ""), "BodyText"))
                row.addWidget(self._source(o))
            row.addStretch(1)
            v.addLayout(row)

    def _source(self, o: dict) -> QWidget:
        """Where to get an item it asks for: craft it, fly it, mine it, earn it, or buy it (UEX)."""
        name, cls = o.get("name", ""), o.get("class") or ""
        if self.view.craftable(name):
            return _link("Craft it ↗", lambda _c=False, u=blueprints_url(name): osutil.open_url(u),
                         "Its blueprint on sc-toolbox.com")
        if o.get("vehicle") and cls:
            return _link("The ship ↗", lambda _c=False, u=ship_url(cls): osutil.open_url(u))
        ore = self.view.mining_resource(cls, name)
        if ore:
            return _link("Where to mine →", lambda _c=False, r=ore: self.view.open_tool.emit("mining", r))
        if cls.lower() in self.view.rewarded_classes():
            return _link("Missions paying it →", lambda _c=False, n=name: self.view.search_for(n))
        return _link("Buy on UEX ↗", lambda _c=False, u=uex_selling_url(name): osutil.open_url(u),
                     "Players selling it on uexcorp.space, cheapest first")

    def _taking(self, v: QVBoxLayout, offered: str, where: str, all_needs: bool) -> None:
        c, m = self.m["c"], self.m
        self._section(v, "Taking it")
        f = _Facts()
        f.add("Offered by", offered)
        f.add("Where", where)
        if m["rank"]:
            rank = m["rank"] + (f" to {c['max_rank']}" if c.get("max_rank") else "")
            if m["rank_index"] is not None:
                rank += f" · step {m['rank_index'] + 1} of the ladder"
            if c.get("rank_ladder") not in (None, "", "Standing"):
                rank += f" ({c['rank_ladder']})"
        else:
            rank = "Anyone"
        f.add("Rank", rank)
        for req in c.get("requirements") or []:
            if req.get("guild"):    # 5.0 career boards: the guild's rank is needed as well
                top = f" to {req['max_rank']}" if req.get("max_rank") else ""
                step = f" · step {req['index'] + 1}" if req.get("index") is not None else ""
                f.add("Guild rank", f"{req['rank']}{top} in the {req['who']}{step} (needed as well)")
        if m["chain"]:
            needs = [(self.view.by_id.get(n["id"]), n.get("count") or 1) for n in c.get("needs") or []]
            needs = [(x, n) for x, n in needs if x]
            counts = any(n != 1 for _x, n in needs)
            if not needs:
                text = f"{m['chain']} earlier {'mission' if m['chain'] == 1 else 'missions'} done"
            elif counts:
                text = f"{m['chain']} points from completing these:"
            elif m["chain"] == 1:
                text = "Done first:" if len(needs) == 1 else "One of these done first:"
            else:
                text = f"{m['chain']} completions of these:"
            rows: list = [label(text, "BodyText")]
            shown = needs if all_needs else needs[:6]
            for x, n in shown:
                line = QHBoxLayout()
                line.setSpacing(6)
                line.addWidget(_link(x["title"], lambda _c=False, x=x: self.view._show_detail(x)))
                extra = " · ".join(p for p in (x["rank"], f"counts {n}" if counts else "") if p)
                if extra:
                    line.addWidget(label(f"· {extra}", "MutedText"))
                line.addStretch(1)
                rows.append(line)
            if len(needs) > len(shown):
                rows.append(_link(f"Show all {len(needs)}", lambda: self.view._show_detail(
                    m, all_needs=True, push=False)))
            f.add("Needs", _lines(*rows))
        if c.get("crimestat"):
            f.add("CrimeStat", "–".join(f"{x:g}" for x in c["crimestat"]))
        rules = c.get("rules") or {}
        if m["once_only"]:
            f.add("Repeat", "Once only")
        else:
            f.add("Repeat", "Repeatable" + (f", then a {_duration(rules['cooldown'])} wait" if rules.get("cooldown")
                                            else ""))
        if rules:
            abandon = ("Abandoned: you can take it again" + (f" after {_duration(rules['abandon_cooldown'])}"
                                                            if rules.get("abandon_cooldown") else "")
                       if rules.get("reaccept_abandoned") else "Abandoned: it’s gone")
            failed = "failed: you can take it again" if rules.get("reaccept_failed") else "failed: it’s gone"
            f.add("If you drop it", f"{abandon}; {failed}.")
        players = "Can be shared with your party" if c.get("can_share") else "Solo, can’t be shared"
        if (c.get("max_players") or 0) > 1:
            players += f" · up to {c['max_players']}"
        f.add("Players", players)
        f.add("In the game since", m["added"] or "—")
        v.addLayout(f)

    def _work(self, v: QVBoxLayout) -> None:
        c, m = self.m["c"], self.m
        self._section(v, "The work")
        f = _Facts()
        stages: dict[str, list[str]] = {}
        for e in c.get("enemies") or []:
            part = (f"{e['count']} × " if e.get("count") else "") + (e.get("name") or "")
            part += " (ships)" if e.get("kind") == "ship" else ""
            part += " (target)" if e.get("target") else ""
            stages.setdefault(e.get("stage") or "", []).append(part)
        if stages:
            f.add("Enemies", _lines(*[label((f"<b>{html.escape(s)}:</b> " if s else "")
                                            + html.escape(", ".join(parts)), "BodyText", wrap=True, rich=True)
                                      for s, parts in stages.items()]))
        elif m["combat"]:
            f.add("Combat", ", ".join("Ship combat" if x == "ship" else "On foot" for x in m["combat"]))
        cargo = c.get("cargo") or []
        if cargo:
            rows: list = []
            for cg in cargo:
                res = (cg.get("resource") or "").replace("[!]", "").strip()
                rows.append(label(f"{res}: {_scu(cg.get('min_scu'), cg.get('max_scu'))} SCU", "BodyText"))
            first = next(((cg.get("resource") or "").replace("[!]", "").strip() for cg in cargo
                          if cg.get("resource")), "")
            if first:
                rows.append(_link(f"Find {first} in the Mining Finder →",
                                  lambda _c=False, r=first: self.view.open_tool.emit("mining", r)))
            f.add("Cargo", _lines(*rows))
        if c.get("salvage_percent"):
            f.add("Salvage", f"{c['salvage_percent']}% of the hull to strip")
        steps = c.get("stages") or []
        if steps:
            f.add("Steps", _lines(*[label(f"{i}. {s.get('name', '')}", "BodyText", wrap=True)
                                    for i, s in enumerate(steps, 1)]))
        if f.rowCount():
            v.addLayout(f)
        detail = c.get("difficulty_detail") or {}
        if detail:
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(5)
            for r, (name, d) in enumerate(detail.items()):
                grid.addWidget(label(name[:1].upper() + name[1:], "BodyText"), r, 0)
                grid.addWidget(kit.Bar((d.get("level") or 0) / 7, None, 110), r, 1)
                grid.addWidget(Elided(d.get("text") or "", "MutedText"), r, 2)
            grid.setColumnStretch(2, 1)
            v.addLayout(grid)
            v.addWidget(label("The game’s own difficulty rating, 1–7.", "MutedText"))
        if not f.rowCount() and not detail:
            v.addWidget(label("The game files don't describe it.", "MutedText"))


# -- the view ------------------------------------------------------------------------

def _rep_rewards_text(m: dict, c: dict) -> str:
    """Every rep it pays: the contractor's and the guild's ("+200 with Shubin Interstellar, +200 with …")."""
    parts = [f"+{r['amount']:,} with {r.get('who') or ('the guild' if r.get('guild') else 'them')}"
             for r in c.get("rep_rewards") or []]
    if not parts and m["rep"]:
        parts.append(f"+{m['rep']:,} with {m['contractor'] or m['faction']}")
    if m["rep_calculated"]:
        parts.append(f"rep with {m['contractor'] or m['faction']} worked out by the game when offered")
    return ", ".join(parts) or "None"


def _defaults() -> dict:
    return {"kind": "", "contractors": set(), "guilds": set(), "rank_min": 0, "rank_max": None, "systems": set(), "tri": {},
            "min_pay": None, "min_rep": None, "types": set(), "max_minutes": None, "max_difficulty": 7,
            "scu_min": None, "scu_max": None, "added": None, "events": set()}


class MissionsView(kit.ToolPage):
    def __init__(self, channel: str, parent=None):
        super().__init__("missions", "Mission Database",
                         "Every mission in the game: search by name, contractor or the blueprints it rewards",
                         web_url=WEB_URL, parent=parent)
        self.channel = channel
        self.paths = channel_mod.resolve_channel_paths(settings.current().game_root, channel)
        self.missions: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self._raw: list[dict] = []
        self._added: dict[str, str] = {}      # contract id -> the patch it first appeared in
        self._versions: list[str] = []
        self._rank_top = 0
        self.owned: set[str] | None = None
        self.f = _defaults()
        self.shown = PAGE
        self.selected: dict | None = None
        self._history: list[tuple[dict, dict]] = []
        self._columns = 2
        self._table_rows: list[dict] = []
        self._data = None
        self._mining_names: dict[str, str] | None = None
        self._rewarded: set[str] | None = None
        self._loader = datahub.GameDataWaiter("contracts", self)
        self._loader.ready.connect(self._on_loaded)
        self._loader.progress.connect(self.show_message)
        self._loader.failed.connect(lambda msg: self.show_empty(
            "Couldn't read the game files", msg.splitlines()[0] if msg else "",
            "Open Settings", lambda: self.window().show_tool("settings")))
        self._owned_loader = _OwnedLoader(self)
        self._owned_loader.loaded.connect(self._on_owned)
        self._debounce = QTimer(self, singleShot=True, interval=180, timeout=self._render)
        self._build_ui()

    # -- layout ---------------------------------------------------------------------
    def _build_ui(self) -> None:
        f = self.filters
        self.search = f.add_search("Mission, contractor or blueprint", 300)
        self.search.textChanged.connect(lambda _t: self._debounce.start())
        self.kind_combo = kit.Dropdown(min_width=175, tip="Kind of mission")
        self.kind_combo.setIconSize(QSize(16, 16))
        self.kind_combo.activated.connect(lambda _i: self._set("kind", self.kind_combo.currentData() or ""))
        f.add(self.kind_combo)
        self.menus = {
            "contractor": _MenuButton("Contractor && rank", self._menu_contractor),
            "system": _MenuButton("System", self._menu_system),
            "rewards": _MenuButton("Rewards", self._menu_rewards),
            "more": _MenuButton("More", self._menu_more),
        }
        for b in self.menus.values():
            f.add(b)
        self.sort = kit.Dropdown(SORTS, marks=False)
        self.sort.activated.connect(lambda _i: self._render())
        f.add_sort(self.sort)
        self.view_mode = kit.Segmented([("cards", "Cards"), ("table", "Table")], "cards", compact=True)
        self.view_mode.changed.connect(lambda _v: self._render())
        f.add(self.view_mode)
        self.result.clear_requested.connect(self._clear)

        self.stack = QStackedWidget()
        self.grid_scroll = kit.scroll_area()
        self.stack.addWidget(self.grid_scroll)
        self.table = QTableWidget(0, len(COLUMNS), objectName="MsTable")
        self.table.setHorizontalHeaderLabels([h for h, _k in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setMouseTracking(True)
        self.table.viewport().setCursor(Qt.PointingHandCursor)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSortIndicatorShown(True)
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._sort_by_column)
        self.table.cellClicked.connect(lambda r, _c: self._open_detail(self._table_rows[r])
                                       if r < len(self._table_rows) else None)
        self.stack.addWidget(self.table)
        self.set_content(self.stack)

        self.detail_scroll = kit.scroll_area()
        self.stack.addWidget(self.detail_scroll)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape, context=Qt.WidgetWithChildrenShortcut)
        self.show_message("Loading the mission database…")

    # -- lifecycle ------------------------------------------------------------------
    def activate(self) -> None:
        if not self._raw:
            self._loader.request(self.paths.channel_root)
        if self.owned is None:
            self._owned_loader.run()

    def craftable(self, name: str) -> bool:
        """Has a crafting blueprint (armour, weapons, metamaterials…)."""
        return bool(self._data and name and self._data.blueprint_category(name))

    def mining_resource(self, cls: str, name: str) -> str | None:
        """The Mining Finder's name for an ore or mineral ("Jaclium (Ore)" → "Jaclium"), if it has it."""
        if not cls.lower().startswith(("harvestable_mineral", "harvestable_ore")):
            return None
        if self._mining_names is None:
            data = datahub.read_game("mining", self.paths.channel_root) or {}
            self._mining_names = {r["name"].lower(): r["name"] for r in (data.get("resources") or {}).values()
                                  if r.get("name")}
        return self._mining_names.get(re.sub(r"\s*\(.*\)$", "", name).strip().lower())

    def rewarded_classes(self) -> set[str]:
        """Item classes some mission pays (Wikelo Favor, scrip…), lower case."""
        if self._rewarded is None:
            self._rewarded = {(i.get("class") or "").lower() for m in self.missions for i in m["items"]}
        return self._rewarded

    def search_for(self, text: str) -> None:
        """From a mission's page: back to the list, searching for this."""
        self._close_detail()
        self.focus_on(text)

    def focus_on(self, text: str) -> None:
        """Links from other tools: search for this (a mission, contractor or blueprint)."""
        self.search.setText(str(text))
        self._render()

    def _on_loaded(self, data) -> None:
        self._data = data if hasattr(data, "blueprint_category") else None
        self._raw = data.all() if hasattr(data, "all") else list((data or {}).get("contracts", {}).values())
        # Only the installed patch's data counts as "seen in this patch".
        self._added, self._versions = contracts_mod.first_seen(
            self.paths.channel_root, [c.get("id") for c in self._raw if c.get("id")], record=self._loader.current)
        self._summarise()
        self._rank_top = max([m["rank_index"] for m in self.missions if m["rank_index"] is not None] or [0])
        self.set_data_chip(f"Game data <b>{self.channel}</b> · {len(self.missions):,} missions")
        self._render()

    def _on_owned(self, owned: set) -> None:
        self.owned = owned
        if self._raw:
            self._summarise()
            self._render()
            if self._history:
                m, opts = self._history[-1]
                fresh = self.by_id.get(m["id"])
                if fresh:
                    self._history[-1] = (fresh, opts)
                    self._show_page()

    def _summarise(self) -> None:
        owned = self.owned or set()
        self.missions = [_summary(c, owned, self._added) for c in self._raw]
        self._rewarded = None
        # The game spells some contractors two ways ("Citizens For / for Prosperity"): one name, the
        # most used spelling.
        spellings: dict[str, dict[str, int]] = {}
        for m in self.missions:
            if m["contractor"]:
                names = spellings.setdefault(m["contractor"].lower(), {})
                names[m["contractor"]] = names.get(m["contractor"], 0) + 1
        best = {low: max(names, key=names.get) for low, names in spellings.items()}
        for m in self.missions:
            if m["contractor"]:
                m["contractor"] = best[m["contractor"].lower()]
        self.by_id = {m["id"]: m for m in self.missions if m["id"]}

    # -- the dropdowns -----------------------------------------------------------------
    def _set(self, key: str, value, now: bool = True) -> None:
        self.f[key] = value
        self._render() if now else self._debounce.start()

    def _toggle(self, key: str, value: str, on: bool) -> None:
        (self.f[key].add if on else self.f[key].discard)(value)
        self._render()

    def _counted(self, values) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for v in values:
            if v:
                counts[v] = counts.get(v, 0) + 1
        return sorted(counts.items(), key=lambda kv: kv[0].lower())

    def _rank_name(self, step: int) -> str:
        names: dict[str, int] = {}
        for m in self.missions:
            if m["rank_index"] != step or not m["rank"]:
                continue
            if self.f["contractors"] and m["contractor"] not in self.f["contractors"]:
                continue
            names[m["rank"]] = names.get(m["rank"], 0) + 1
        best = max(names, key=names.get) if names else ""
        return f"{step + 1}. {best}" if best else f"Rank {step + 1}"

    def _rank_combo(self, key: str, default: int) -> kit.Dropdown:
        combo = kit.Dropdown([(self._rank_name(r), r) for r in range(self._rank_top + 1)], marks=False)
        value = self.f[key] if self.f[key] is not None else default
        combo.setCurrentIndex(max(0, combo.findData(value)))
        combo.activated.connect(lambda _i: self._set(key, combo.currentData()))
        return combo

    def _shown_missions(self) -> list[dict]:
        return [m for m in self.missions if not m["event"] or m["event"] in self.f["events"]]

    def _menu_contractor(self, lay) -> None:
        picks = [_Pick(name, n, name in self.f["contractors"], lambda on, v=name: self._toggle("contractors", v, on))
                 for name, n in self._counted(m["contractor"] for m in self._shown_missions())]
        lay.addWidget(_group("Contractor", _flow(picks)))
        guilds = self._counted(m["guild"] for m in self._shown_missions() if m["guild"])
        if guilds or self.f["guilds"]:      # guilds came with 5.0
            lay.addWidget(_group("Guild", _flow([
                _Pick(g, n, g in self.f["guilds"], lambda on, v=g: self._toggle("guilds", v, on)) for g, n in guilds])))
        lay.addWidget(_group("Rank needed", self._rank_combo("rank_min", 0), label("to", "MutedText"),
                             self._rank_combo("rank_max", self._rank_top)))

    def _menu_system(self, lay) -> None:
        counts = dict(self._counted(s for m in self._shown_missions() for s in m["systems"]))
        picks = [_Pick(s, counts[s], s in self.f["systems"], lambda on, v=s: self._toggle("systems", v, on),
                       hue_colour(s)) for s in STAR_SYSTEMS if s in counts]
        lay.addWidget(_group("", _flow(picks)))

    def _tri(self, key: str) -> _Tri:
        def changed(state):
            if state is None:
                self.f["tri"].pop(key, None)
            else:
                self.f["tri"][key] = state
            self._render()
        return _Tri(TRI_LABEL[key], self.f["tri"].get(key), changed)

    def _menu_rewards(self, lay) -> None:
        keys = [k for k, _l, _t, g in TRIS if g == "pays" and (k != "missing" or self.owned is not None)]
        lay.addWidget(_group("Pays", *[self._tri(k) for k in keys]))
        lay.addWidget(_group("At least",
                             _number_input("Any aUEC", self.f["min_pay"], lambda n: self._set("min_pay", n, False)),
                             _number_input("Any rep", self.f["min_rep"], lambda n: self._set("min_rep", n, False))))

    def _menu_more(self, lay) -> None:
        types = [_Pick(t, n, t in self.f["types"], lambda on, v=t: self._toggle("types", v, on))
                 for t, n in self._counted(m["type"] for m in self._shown_missions())]
        lay.addWidget(_group("Type", _flow(types)))
        lay.addWidget(_group("Taking it", *[self._tri(k) for k, _l, _t, g in TRIS if g == "taking"],
                             kit.caps("The work"), *[self._tri(k) for k, _l, _t, g in TRIS if g == "work"]))
        difficulty = kit.Dropdown(DIFFICULTIES, marks=False)
        difficulty.setCurrentIndex(max(0, difficulty.findData(self.f["max_difficulty"])))
        difficulty.activated.connect(lambda _i: self._set("max_difficulty", difficulty.currentData()))
        added = kit.Dropdown([("Any patch", None)] + [
            (v + (" or earlier" if i == len(self._versions) - 1 else ""), v) for i, v in enumerate(self._versions)],
            marks=False)
        added.setCurrentIndex(max(0, added.findData(self.f["added"])))
        added.activated.connect(lambda _i: self._set("added", added.currentData()))
        lay.addWidget(_group(
            "Time and difficulty",
            _number_input("Any minutes", self.f["max_minutes"], lambda n: self._set("max_minutes", n, False), 214),
            difficulty,
            kit.caps("Cargo (SCU)"),
            _pair(_number_input("From", self.f["scu_min"], lambda n: self._set("scu_min", n, False)),
                  _number_input("To", self.f["scu_max"], lambda n: self._set("scu_max", n, False))),
            kit.caps("Added in"), added))
        events = self._counted(m["event"] for m in self.missions)
        if events:
            lay.addWidget(_group("Events", *[
                _Pick(e, n, e in self.f["events"], lambda on, v=e: self._toggle("events", v, on)) for e, n in events]))

    # -- filtering -------------------------------------------------------------------
    def _clear(self) -> None:
        self.search.clear()
        self.f = _defaults()
        self._render()

    def _passes(self, m: dict, words: list[str]) -> bool:
        f = self.f
        if f["systems"] and m["systems"] and not f["systems"] & set(m["systems"]):
            return False
        if f["contractors"] and m["contractor"] not in f["contractors"]:
            return False
        if f["guilds"] and m["guild"] not in f["guilds"]:
            return False
        if f["types"] and m["type"] not in f["types"]:
            return False
        low, high = f["rank_min"] or 0, self._rank_top if f["rank_max"] is None else f["rank_max"]
        if not low <= (m["rank_index"] or 0) <= high:
            return False
        if f["added"] and m["added"] != f["added"]:
            return False
        for key, want in f["tri"].items():
            if TRI_TEST[key](m) != want:
                return False
        if f["min_pay"] is not None and (m["pay"] or 0) < f["min_pay"]:
            return False
        if f["min_rep"] is not None and (m["rep"] or 0) < f["min_rep"]:
            return False
        if f["max_minutes"] is not None and (not m["minutes"] or m["minutes"] > f["max_minutes"]):
            return False
        if f["max_difficulty"] < 7 and (m["max_difficulty"] or 0) > f["max_difficulty"]:
            return False
        if f["scu_min"] is not None and m["scu"] < f["scu_min"]:
            return False
        if f["scu_max"] is not None and m["scu"] > f["scu_max"]:
            return False
        return not words or all(w in m["text"] for w in words)

    def _visible(self) -> tuple[list[dict], int, list[dict]]:
        """(the missions shown, event missions hidden, the matches before the kind tile)."""
        words = self.search.text().lower().split()
        hidden = 0
        matches = []
        for m in self.missions:
            if m["event"] and m["event"] not in self.f["events"]:
                hidden += 1
                continue
            if self._passes(m, words):
                matches.append(m)
        out = [m for m in matches if not self.f["kind"] or m["kind"] == self.f["kind"]]
        key = self.sort.currentData()
        sorters = {
            "title": lambda m: m["title"].lower().lstrip("["),
            "pay": lambda m: m["pay"] if m["pay"] is not None else -1e12,
            "rep": lambda m: m["rep"] or -1,
            "guild_rep": lambda m: m["guild_rep"] or -1,
            "blueprints": lambda m: len(m["bp_items"]),
            "missing": lambda m: m["missing"],
            "items": lambda m: len(m["items"]),
            "rank": lambda m: m["rank_index"] or 0,
            "time": lambda m: m["minutes"] or 1e6,
            "difficulty": lambda m: m["difficulty"] if m["difficulty"] is not None else 8,
            "contractor": lambda m: m["contractor"].lower(),
            "system": lambda m: ", ".join(m["systems"]) or "~",
        }
        out.sort(key=lambda m: m["title"].lower())
        out.sort(key=sorters.get(key, sorters["title"]), reverse=key in SORT_DESC)
        return out, hidden, matches

    def _chips(self) -> list:
        f, chips = self.f, []

        def drop(key, value=None):
            def go(_c=False):
                if value is None:
                    self.f[key] = _defaults()[key]
                else:
                    self.f[key].discard(value)
                self._render()
            return go
        if f["kind"]:
            chips.append((dict(KINDS).get(f["kind"], f["kind"]), drop("kind")))
        if self.search.text().strip():
            chips.append((f"“{self.search.text().strip()}”", lambda _c=False: self.search.clear()))
        for key in ("contractors", "guilds", "systems", "types", "events"):
            for v in sorted(f[key]):
                chips.append((v, drop(key, v)))
        if (f["rank_min"] or 0) > 0 or (f["rank_max"] is not None and f["rank_max"] < self._rank_top):
            high = self._rank_top if f["rank_max"] is None else f["rank_max"]

            def ranks(_c=False):
                self.f["rank_min"], self.f["rank_max"] = 0, None
                self._render()
            chips.append((f"Rank {f['rank_min'] + 1}–{high + 1}", ranks))
        for key, want in f["tri"].items():
            def tri(_c=False, k=key):
                self.f["tri"].pop(k, None)
                self._render()
            chips.append((("" if want else "Not: ") + TRI_LABEL[key], tri))
        for key, text in (("min_pay", "≥ {:,} aUEC"), ("min_rep", "Rep ≥ {:,}"), ("max_minutes", "≤ {} min")):
            if f[key] is not None:
                chips.append((text.format(f[key]), drop(key)))
        if f["max_difficulty"] < 7:
            chips.append((f"Difficulty ≤ {f['max_difficulty']}", drop("max_difficulty")))
        if f["scu_min"] is not None or f["scu_max"] is not None:
            def scu(_c=False):
                self.f["scu_min"] = self.f["scu_max"] = None
                self._render()
            chips.append((f"Cargo {f['scu_min'] or 0}–{f['scu_max'] if f['scu_max'] is not None else '∞'} SCU", scu))
        if f["added"]:
            chips.append((f"Added in {f['added']}", drop("added")))
        return chips

    def _menu_counts(self) -> None:
        f = self.f
        ranks = int((f["rank_min"] or 0) > 0 or (f["rank_max"] is not None and f["rank_max"] < self._rank_top))
        tri = f["tri"]
        self.menus["contractor"].set_count(len(f["contractors"]) + len(f["guilds"]) + ranks)
        self.menus["system"].set_count(len(f["systems"]))
        self.menus["rewards"].set_count(sum(1 for k, _l, _t, g in TRIS if g == "pays" and k in tri)
                                        + (f["min_pay"] is not None) + (f["min_rep"] is not None))
        self.menus["more"].set_count(
            len(f["types"]) + len(f["events"]) + sum(1 for k, _l, _t, g in TRIS if g != "pays" and k in tri)
            + (f["max_minutes"] is not None) + (f["max_difficulty"] < 7)
            + (f["scu_min"] is not None or f["scu_max"] is not None) + bool(f["added"]))

    # -- rendering ----------------------------------------------------------------------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._relayout)

    def _wanted_columns(self) -> int:
        return max(1, min(4, (self.body.width() - 14) // CARD_MIN_WIDTH))

    def _relayout(self) -> None:
        if not self.missions:
            return
        if self.view_mode.value() == "cards" and self._wanted_columns() != self._columns:
            self._render(keep_page=True)

    def _render_kinds(self, matches: list[dict]) -> None:
        """The kind dropdown: each kind with how many match the other filters (and how many pay
        blueprints you don't have)."""
        counts: dict[str, int] = {}
        missing: dict[str, int] = {}
        for m in matches:
            counts[m["kind"]] = counts.get(m["kind"], 0) + 1
            if m["missing"]:
                missing[m["kind"]] = missing.get(m["kind"], 0) + 1
        known = self.owned is not None

        combo = self.kind_combo
        combo.blockSignals(True)
        combo.clear()

        def add(key, title, n, miss):
            combo.addItem(QIcon(kind_icon(key or "all", size=16)), f"{title} · {n:,}", key)
            if known and miss:
                combo.setItemData(combo.count() - 1, f"{miss:,} pay blueprints you don't have", Qt.ToolTipRole)
        add("", "All kinds", len(matches), sum(missing.values()))
        for key, title in KINDS:
            if counts.get(key) or self.f["kind"] == key:
                add(key, title, counts.get(key, 0), missing.get(key))
        combo.setCurrentIndex(max(0, combo.findData(self.f["kind"])))
        combo.blockSignals(False)

    def _sort_by_column(self, col: int) -> None:
        key = COLUMNS[col][1]
        if key:
            self.sort.setCurrentIndex(max(0, self.sort.findData(key)))
            self._render()

    def _render(self, keep_page: bool = False) -> None:
        if not self.missions or self._history:
            return
        if not keep_page:
            self.shown = PAGE
        visible, hidden, matches = self._visible()
        self._render_kinds(matches)
        self._menu_counts()
        total = len(self.missions)
        n = len(visible)
        text = f"{n:,} of {total:,} missions" if n != total else f"{total:,} missions"
        if hidden:
            text += f" · {hidden} event missions hidden (pick events under More)"
        self.result.set_count(text)
        self.result.set_chips(self._chips(), clearable=None)
        self.show_content()
        table = self.view_mode.value() == "table"
        self.stack.setCurrentWidget(self.table if table else self.grid_scroll)
        if not visible:
            self.stack.setCurrentWidget(self.grid_scroll)
            self.grid_scroll.setWidget(kit.EmptyState(
                "No mission matches",
                "Try fewer words, another kind or system, or clear the filters.", "Clear filters", self._clear))
            return
        if table:
            self._render_table(visible)
        else:
            self._render_cards(visible, keep_page)

    def _render_cards(self, visible: list[dict], keep_page: bool) -> None:
        words = self.search.text().lower().split()
        self._columns = self._wanted_columns()
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setSpacing(10)
        cols = self._columns
        for i, m in enumerate(visible[:self.shown]):
            note = None
            if words:
                head = f"{m['title']} {m['contractor']} {m['type']}".lower()
                if not all(w in head for w in words):
                    hit = lambda names: [n for n in names if any(w in n.lower() for w in words)][:3]
                    wants = hit([o.get("name") or "" for line in m["hand_in"] for o in line])
                    if hit(m["bp_items"]):
                        note = ("Blueprint: " + ", ".join(hit(m["bp_items"])), "MatchText")
                    elif wants and not hit([i.get("name") or "" for i in m["items"]]):
                        note = ("Wants: " + ", ".join(wants), "MatchText")
            if note is None and m["items"]:
                note = ("Items: " + ", ".join(item_label(i) for i in m["items"]), "MsWho")
            card = MissionCard(m, note, m is self.selected, self.owned is not None)
            card.clicked.connect(self._open_detail)
            grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        rows = (min(len(visible), self.shown) + cols - 1) // cols
        if len(visible) > self.shown:
            more = kit.button(f"Show more ({len(visible) - self.shown:,} left)", slot=self._show_more)
            grid.addWidget(more, rows, 0, 1, cols, Qt.AlignHCenter)
            rows += 1
        grid.setRowStretch(rows, 1)
        keep = self.grid_scroll.verticalScrollBar().value() if keep_page else 0
        self.grid_scroll.setWidget(host)
        self.grid_scroll.verticalScrollBar().setValue(keep)

    def _render_table(self, visible: list[dict]) -> None:
        t = self.table
        t.setUpdatesEnabled(False)
        t.clearContents()
        t.setRowCount(len(visible))
        known = self.owned is not None
        icons: dict[str, QIcon] = {}
        right = Qt.AlignRight | Qt.AlignVCenter
        for r, m in enumerate(visible):
            pay = m["pay"]
            if m["bp_items"]:
                bps = f"{m['owned']} / {len(m['bp_items'])}" if known else str(len(m["bp_items"]))
            else:
                bps = "—"
            cells = [m["title"], m["contractor"] or "—", " · ".join(m["systems"]) or "Anywhere", m["type"] or "—",
                     m["rank"] or ("Any" if not m["guild_rank"] else "—"),
                     signed_auec(pay) if pay is not None else "—", _rep_text(m),
                     f"+{m['guild_rep']:,}" if m["guild_rep"] else "—", bps,
                     str(len(m["items"])) if m["items"] else "—"]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 0:
                    item.setForeground(QColor(PALETTE["text_primary"]))
                    item.setToolTip(m["title"])
                if col == 2:
                    item.setForeground(QColor(hue_colour(m["systems"][0]) if len(m["systems"]) == 1
                                              else PALETTE["text_secondary"] if m["systems"] else PALETTE["text_muted"]))
                if col == 3:
                    if m["kind"] not in icons:
                        icons[m["kind"]] = QIcon(kind_icon(m["kind"], size=16))
                    item.setIcon(icons[m["kind"]])
                if COLUMNS[col][1] in NUMERIC:
                    item.setTextAlignment(right)
                if COLUMNS[col][1] == "items" and m["items"]:
                    item.setToolTip("\n".join(item_label(i) for i in m["items"]))
                if col == 4 and m["guild_rank"]:
                    item.setToolTip(f"{m['rank'] or 'Any rank'} with {m['contractor']}, "
                                    f"and {m['guild_rank']} in the {m['guild']}")
                if col == 5 and (pay or 0) < 0:
                    item.setForeground(QColor(PALETTE["warning"]))
                elif text == "—" and col != 2:
                    item.setForeground(QColor(PALETTE["text_muted"]))
                t.setItem(r, col, item)
        self._table_rows = visible
        key = self.sort.currentData()
        col = next((i for i, (_h, k) in enumerate(COLUMNS) if k == key), -1)
        t.horizontalHeader().setSortIndicator(col, Qt.DescendingOrder if key in SORT_DESC else Qt.AscendingOrder)
        t.setUpdatesEnabled(True)

    def _show_more(self) -> None:
        self.shown += PAGE
        self._render(keep_page=True)

    # -- a mission's page ---------------------------------------------------------------
    def _open_detail(self, m: dict) -> None:
        self._list_scroll = self.grid_scroll.verticalScrollBar().value()
        self._history = []
        self.selected = m
        self._show_detail(m)

    def _show_detail(self, m: dict, all_needs: bool = False, brief_open: bool = False, push: bool = True) -> None:
        opts = {"all_needs": all_needs, "brief_open": brief_open}
        if push or not self._history:
            self._history.append((m, opts))
        else:
            self._history[-1] = (m, opts)
        self._show_page(keep_scroll=not push)

    def _show_page(self, keep_scroll: bool = False) -> None:
        m, opts = self._history[-1]
        at = self.detail_scroll.verticalScrollBar().value() if keep_scroll else 0
        # On a panel card, like the other tools' pages.
        host = QWidget()
        outer = QVBoxLayout(host)
        outer.setContentsMargins(0, 0, 6, 0)
        card = kit.panel()
        inner = QVBoxLayout(card)
        inner.setContentsMargins(0, 0, 0, 0)
        back_to = self._history[-2][0]["title"] if len(self._history) > 1 else ""
        inner.addWidget(_DetailPage(m, self, back_to=back_to, **opts))
        outer.addWidget(card)
        outer.addStretch(1)
        self.detail_scroll.setWidget(host)
        self.detail_scroll.verticalScrollBar().setValue(at)
        for w in (self.filters, self.result):
            w.hide()
        self.show_content()
        self.stack.setCurrentWidget(self.detail_scroll)

    def _go_back(self) -> None:
        if len(self._history) > 1:
            self._history.pop()
            self._show_page()
        else:
            self._close_detail()

    def _close_detail(self) -> None:
        if not self._history:
            return
        self._history = []
        for w in (self.filters, self.result):
            w.show()
        self._render(keep_page=True)
        QTimer.singleShot(0, lambda: self.grid_scroll.verticalScrollBar().setValue(getattr(self, "_list_scroll", 0)))

    def _escape(self) -> None:
        if self._history:
            self._go_back()
        elif self.search.hasFocus() and self.search.text():
            self.search.clear()

    def deactivate(self) -> None:
        pass
