"""My Stats: the player's statistics from every Game.log on disk (app.stats):
all time, the last 30 or 7 days, or the last play session. Headline figures
first, then a card per topic. Read on opening and on Refresh; nothing is
stored.

"This session" is live while you play: the main window's session tracker (live log: missions, rep
per faction) and the game's telemetry (Use telemetry: performance, aUEC). The aUEC cards come from
app.money, this PC's own record: telemetry is never synced online.
"""

from __future__ import annotations

import re
import threading
import traceback

from datetime import datetime

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import channel as channel_mod, config, datahub, money, settings, stats, telemetry
from app.theme import PALETTE
from app.ui import kit

TILE_COLUMNS = 4
COLUMN_MIN_WIDTH = 260   # a column of a multi-column list
COLUMN_MIN_ROWS = 4      # don't spread a short list into one-row columns
GLYPHS = config.ASSETS_DIR / "icons" / "glyphs"


def _label(text: str, name: str, tip: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text, objectName=name)
    lbl.setWordWrap(wrap)
    if tip:
        lbl.setToolTip(tip)
    return lbl


class _Loader(QObject):
    loaded = Signal(object)
    progress = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.without_contracts = False      # the last load had no mission database

    def run(self) -> None:
        def work():
            try:
                root = settings.current().game_root
                ch = channel_mod.pick_default_channel(root)
                lookup = None
                if ch:
                    # Mission details are a bonus: stats work without them. The
                    # database is built by app.datahub (once per patch); if it
                    # isn't there yet, ask for it and reload when it is.
                    channel_root = channel_mod.resolve_channel_paths(root, ch).channel_root
                    try:
                        lookup = datahub.read_game("contracts", channel_root)
                    except Exception:
                        traceback.print_exc()
                    if lookup is None:
                        datahub.hub().ensure_game(["contracts"], channel_root)
                self.without_contracts = lookup is None
                self.progress.emit("Reading your game logs…")
                self.loaded.emit(stats.load(
                    root, lookup,
                    progress=lambda done, total: self.progress.emit(f"Reading your game logs… {done}/{total}")))
            except Exception as exc:
                traceback.print_exc()
                self.failed.emit(str(exc))
        threading.Thread(target=work, daemon=True).start()


def _glyph_icon(name: str) -> QIcon:
    """A white glyph PNG, tinted muted (off) and bright (selected)."""
    icon = QIcon()
    source = QPixmap(str(GLYPHS / f"{name}.png"))
    if source.isNull():
        return icon
    for colour, state in ((PALETTE["text_muted"], QIcon.Off), (PALETTE["text_primary"], QIcon.On)):
        pix = QPixmap(source.size())
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.drawPixmap(0, 0, source)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(pix.rect(), QColor(colour))
        p.end()
        icon.addPixmap(pix, QIcon.Normal, state)
    return icon


class _RowList(QWidget):
    """Name / value rows. Shows `limit` rows and a "…and n more" button that
    expands the list in place; with `columns`, the rows flow into as many
    columns as the width allows (top to bottom, then across)."""

    def __init__(self, rows: list, limit: int | None, columns: bool, parent=None):
        super().__init__(parent)
        self._limit = limit if limit and len(rows) > limit else None
        self._columns = columns
        self._expanded = False
        self._ncols = 0
        self._cells = []
        for name, value in rows:
            left = _label(name, "RankName", name)
            left.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            right = _label(value, "RankValue")
            right.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self._cells.append((left, right))
        self._v = v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self._grid_box = None   # rebuilt on each layout: a grid keeps its old rows/columns
        self._more = None
        if self._limit:
            self._more = QPushButton(objectName="MoreButton")
            self._more.setCursor(Qt.PointingHandCursor)
            self._more.clicked.connect(self._toggle)
            v.addWidget(self._more, alignment=Qt.AlignLeft)
        self._layout_rows(self._wanted_columns(self.width()))

    def _shown(self) -> int:
        return len(self._cells) if self._expanded or not self._limit else self._limit

    def _wanted_columns(self, width: int) -> int:
        if not self._columns:
            return 1
        return max(1, min(width // COLUMN_MIN_WIDTH, -(-self._shown() // COLUMN_MIN_ROWS)))

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self._layout_rows(self._wanted_columns(self.width()))

    def _layout_rows(self, ncols: int) -> None:
        self._ncols = ncols
        shown = self._shown()
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(2)
        per_col = max(1, -(-shown // ncols))
        for i, (left, right) in enumerate(self._cells):
            visible = i < shown
            if visible:
                r, c = i % per_col, i // per_col
                grid.addWidget(left, r, c * 3)
                grid.addWidget(right, r, c * 3 + 1)
            else:
                left.setParent(box)
            left.setVisible(visible)
            right.setVisible(visible)
        for c in range(ncols):
            grid.setColumnStretch(c * 3, 1)
            if c:
                grid.setColumnMinimumWidth(c * 3 - 1, 14)   # gap between columns
        for _left, right in self._cells[shown:]:
            right.setParent(box)
        if self._grid_box is not None:
            self._grid_box.deleteLater()
        self._grid_box = box
        self._v.insertWidget(0, box)
        if self._more is not None:
            self._more.setText("Show less" if self._expanded
                               else f"…and {len(self._cells) - self._limit} more")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wanted = self._wanted_columns(event.size().width())
        if wanted != self._ncols:
            self._layout_rows(wanted)


_NUM_RE = re.compile(r"^(?:(\d+)h)?\s*(?:(\d+)m)?$")


def _number(value: str) -> float | None:
    """A row value as a number for its bar: '1,204' → 1204, '11h 48m' → 708
    (minutes); None if it isn't a plain count or duration."""
    text = value.strip()
    plain = text.replace(",", "")
    if plain.isdigit():
        return float(plain)
    m = _NUM_RE.match(text)
    if m and (m.group(1) or m.group(2)):
        return float(int(m.group(1) or 0) * 60 + int(m.group(2) or 0))
    return None


class _SectionCard(kit.Section):
    """One stats section: its figures, then its lists (bars where the values
    are counts), the blueprint section with its type filter."""

    def __init__(self, section: dict, parent=None):
        super().__init__(section["title"], parent)
        if section.get("notice"):
            note = kit.label(section["notice"], "MutedText", wrap=True)
            self.add(note)

        tiles = QGridLayout()
        tiles.setHorizontalSpacing(14)
        tiles.setVerticalSpacing(10)
        for i, (name, value, hint) in enumerate(section["tiles"]):
            tiles.addWidget(kit.Stat(value, name, tip=hint, size="md"), i // TILE_COLUMNS, i % TILE_COLUMNS)
        for c in range(TILE_COLUMNS):
            tiles.setColumnStretch(c, 1)
        self.v.addLayout(tiles)

        if section["title"] == "Missions":
            # How missions ended, as bars: green completed, muted abandoned, red failed.
            ends = {name: value for name, value, _hint in section["tiles"]}
            rows = [(label_, _number(ends.get(key, "0")) or 0, ends.get(key, "0"))
                    for key, label_ in (("Completed", "Completed"), ("Abandoned", "Abandoned"), ("Failed", "Failed"))]
            if any(n for _l, n, _v in rows):
                block = QWidget()
                col = QVBoxLayout(block)
                col.setContentsMargins(0, 2, 0, 0)
                col.setSpacing(6)
                col.addWidget(kit.caps("How they ended"))
                col.addWidget(kit.RankList(rows, colours=[PALETTE["success"], PALETTE["text_muted"],
                                                          PALETTE["danger"]]))
                self.add(block)

        lists = [lst for lst in section.get("lists", []) if lst["rows"]]
        if section.get("filter") and lists:
            self._add_filtered(lists)
        else:
            for lst in lists:
                self.add(self._list_block(lst))
        if section.get("note"):
            self.add(kit.label(section["note"], "MutedText", wrap=True))

    @staticmethod
    def _list_block(lst: dict, count: bool = False) -> QWidget:
        block = QWidget()
        col = QVBoxLayout(block)
        col.setContentsMargins(0, 2, 0, 0)
        col.setSpacing(6)
        title = lst["title"] + (f"  ·  {len(lst['rows'])}" if count else "")
        col.addWidget(kit.caps(title))
        numbers = [_number(v) for _n, v in lst["rows"]]
        if lst.get("columns") or any(n is None for n in numbers):
            col.addWidget(_RowList(lst["rows"], lst.get("limit"), bool(lst.get("columns"))))
        else:
            col.addWidget(kit.RankList([(n, num, v) for (n, v), num in zip(lst["rows"], numbers)],
                                       limit=min(5, lst.get("limit") or 5)))
        return block

    def _add_filtered(self, lists: list[dict]) -> None:
        """A glyph button per list (plus All); shows the chosen list, or all."""
        bar = QHBoxLayout()
        bar.setSpacing(6)
        group = QButtonGroup(self)
        blocks = [(lst["key"], self._list_block(lst, count=True)) for lst in lists]

        def show(key: str) -> None:
            for k, block in blocks:
                block.setVisible(key == "all" or k == key)

        total = sum(len(lst["rows"]) for lst in lists)
        for key, title, count in [("all", "All types", total)] + [
                (lst["key"], lst["title"], len(lst["rows"])) for lst in lists]:
            btn = QPushButton(str(count), objectName="GlyphFilter")
            btn.setIcon(_glyph_icon(key))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{title}: {count}")
            btn.clicked.connect(lambda _c=False, k=key: show(k))
            group.addButton(btn)
            bar.addWidget(btn)
        bar.addStretch(1)
        self.v.addLayout(bar)
        for _key, block in blocks:
            self.add(block)


PERIODS = [("now", "This session"), ("all", "All time"), ("30d", "Last 30 days"), ("7d", "Last 7 days"),
           ("last", "Last session")]
LIVE_REFRESH_MS = 2000
LOCAL_ONLY = "From the game's telemetry. Kept on this PC only: never synced online."


def _num(value, fmt: str = "{:,.0f}", unit: str = "") -> str:
    if value is None or value == "":
        return "—"
    try:
        return fmt.format(float(value)) + unit
    except (TypeError, ValueError):
        return str(value)


def _signed(n: int | None) -> str:
    return "—" if n is None else f"{n:+,} aUEC"


def _rate(bps) -> str:
    if not bps:
        return "—"
    kbps = float(bps) / 1000
    return f"{kbps / 1000:.1f} Mbit/s" if kbps >= 1000 else f"{kbps:.0f} kbit/s"


def money_section(entries: list, single: bool) -> dict | None:
    """The aUEC card for some sessions (app.money entries), or None without any."""
    if not entries:
        return None
    change = sum(e.change for e in entries)
    tiles = [("aUEC change", _signed(change), "Last balance minus the first, per session, summed"),
             ("Came in", f"{sum(e.money_in for e in entries):,}", "Every rise of the balance"),
             ("Went out", f"{sum(e.money_out for e in entries):,}", "Every fall of the balance")]
    if single:
        tiles.append(("Balance", f"{entries[-1].end:,}", "The last balance the game sent"))
    else:
        tiles.append(("Sessions", f"{len(entries)}", "Sessions with telemetry on"))
    rows = []
    for e in sorted(entries, key=lambda e: e.first, reverse=True):
        try:
            when = datetime.fromisoformat(e.first).astimezone().strftime("%d %b %H:%M")
        except ValueError:
            when = e.session
        rows.append((when, f"{e.change:+,}"))
    return {"title": "aUEC", "tiles": tiles,
            "lists": [] if single else [{"title": "By session", "rows": rows, "limit": 8}],
            "note": LOCAL_ONLY}


def _tile(sections: list[dict], section: str, name: str) -> tuple[str, str]:
    for sec in sections:
        if sec["title"] == section:
            for n, value, hint in sec["tiles"]:
                if n == name:
                    return value, hint
    return "—", ""


class StatsView(kit.ToolPage):
    def __init__(self, parent=None):
        super().__init__("stats", "My Stats", "Your play time, missions, blueprints, travel and losses, "
                         "from the game's own logs", parent=parent)
        self.data: dict | None = None
        self.scope = "all"
        self._live = QTimer(self, interval=LIVE_REFRESH_MS, timeout=self._render_live)
        self._loading = False
        self._columns = 2
        self._loader = _Loader(self)
        datahub.hub().updated.connect(self._on_hub_updated)
        self._loader.loaded.connect(self._on_loaded)
        self._loader.progress.connect(lambda msg: self.scope != "now" and self.show_message(msg))
        self._loader.failed.connect(lambda msg: self._on_failed(msg))
        self._build_ui()

    def _build_ui(self) -> None:
        self.periods = kit.Segmented(PERIODS, self.scope)
        self.periods.changed.connect(self._set_scope)
        self.filters.add(self.periods, "Period")
        self.refresh_btn = kit.button("Refresh", tip="Read your game logs again")
        self.refresh_btn.clicked.connect(self._load)
        self.filters.add_right(self.refresh_btn)
        self.scroll = kit.scroll_area()
        self.set_content(self.scroll)
        self.result.hide()

    # -- lifecycle ------------------------------------------------------------------
    def activate(self) -> None:
        if self.data is None and not self._loading:
            self._load()
        if self.scope == "now":
            self._live.start()
            self._render_live()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._live.stop()

    def _load(self) -> None:
        self._loading = True
        self.refresh_btn.setEnabled(False)
        if self.scope != "now":
            self.show_message("Reading your game logs…")
        self._loader.run()

    def _on_hub_updated(self, name: str) -> None:
        if name == "contracts" and self.data is not None and self._loader.without_contracts and not self._loading:
            self._load()

    def _on_loaded(self, data: dict) -> None:
        self._loading = False
        self.refresh_btn.setEnabled(True)
        self.data = data
        self._render()

    def _on_failed(self, message: str) -> None:
        self._loading = False
        self.refresh_btn.setEnabled(True)
        if self.scope == "now":
            return
        self.show_empty("Couldn't read your game logs", message.splitlines()[0] if message else "",
                        "Try again", self._load)

    def _set_scope(self, scope: str | None) -> None:
        if scope is None:
            self.periods.set_value(self.scope)
            return
        self.scope = scope
        if scope == "now":
            self._live.start()
            self._render_live()
            return
        self._live.stop()
        self._render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wanted = 2 if self.width() >= 960 else 1
        if wanted != self._columns:
            self._columns = wanted
            self._render()

    # -- rendering ----------------------------------------------------------------------
    def _render(self) -> None:
        if self.scope == "now":
            self._render_live()
            return
        if self.data is None:
            return
        data = self.data
        if not data["sessions"]:
            self.set_data_chip("")
            self.show_empty("No game logs found",
                            "Check the game folder in Settings. The logs are Game.log and the logbackups "
                            "folder next to it.", "Open Settings", lambda: self.window().show_tool("settings"))
            return
        self.set_data_chip(f"<b>{data['sessions']}</b> sessions · {data['range']}",
                           "Everything the game still keeps: Game.log and the logbackups folder. "
                           "Older logs the game deleted can't be counted.")
        sections = data["scopes"].get(self.scope)
        if sections:
            entries = [e for ch, sid in data.get("session_keys", {}).get(self.scope, [])
                       if (e := money.ledger().get(ch, sid)) is not None]
            extra = money_section(entries, self.scope == "last")
            if extra:
                sections = [*sections, extra]
        if not sections:
            label_ = dict(PERIODS)[self.scope].lower()
            self.show_empty(f"No play sessions in the {label_.removeprefix('last ')}",
                            "Your logs have no game session that started in this period.",
                            "Show all time", lambda: (self.periods.set_value("all"), self._set_scope("all")))
            return
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(12)
        if self.scope == "last":
            v.addWidget(kit.label(f"Last session: {data['last_label']}", "ResultCount"))
        elif self.scope in ("30d", "7d"):
            n = data.get("counts", {}).get(self.scope, 0)
            v.addWidget(kit.label(f"{n} session{'s' if n != 1 else ''} in the "
                                  f"{dict(PERIODS)[self.scope].lower()}", "ResultCount"))
        headline = [
            (*_tile(sections, "Play time", "Time played"), "time played"),
            (*_tile(sections, "Missions", "Completed"), "missions completed"),
            (*_tile(sections, "Missions", "Success rate"), "success rate"),
            (*_tile(sections, "Blueprints", "Received"), "blueprints received"),
        ]
        v.addWidget(kit.StatStrip([(value, caption, hint) for value, hint, caption in headline]))

        # Cards go into the shorter column (by rough height), top to bottom.
        cols = QHBoxLayout()
        cols.setSpacing(12)
        layouts = []
        for _ in range(self._columns):
            lay = QVBoxLayout()
            lay.setSpacing(12)
            layouts.append(lay)
            cols.addLayout(lay, stretch=1)
        heights = [0] * self._columns
        for section in sections:
            col = heights.index(min(heights))
            rows = self._rough_rows(section)
            heights[col] += 3 + (len(section["tiles"]) + TILE_COLUMNS - 1) // TILE_COLUMNS * 2 + rows
            layouts[col].addWidget(_SectionCard(section))
        for lay in layouts:
            lay.addStretch(1)
        v.addLayout(cols)
        v.addStretch(1)
        keep = self.scroll.verticalScrollBar().value()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(keep)
        self.show_content()

    # -- this session, live ---------------------------------------------------------------
    def _live_sections(self) -> tuple[list, list[dict]] | None:
        win = self.window()
        tr = getattr(win, "live_session", None)
        feed = getattr(win, "telemetry", None)
        reading = getattr(getattr(win, "gamelog", None), "state", "") == "reading"
        if tr is None:
            return None
        on = settings.current().telemetry_enabled
        snap = tr.snapshot if feed is not None and feed.live else None
        if not reading and snap is None:
            return None
        playing = (tr.last_time - tr.started) if tr.started and tr.last_time else None
        change = tr.balance_change
        strip = [
            (stats._duration(playing) if playing else "—", "played", ""),
            (f"{tr.completed}", "missions completed", f"{tr.failed} failed" if tr.failed else ""),
            (f"+{tr.rep_earned:,}" if tr.rep_earned else "0", "rep earned", "The contractors' rep, from Game.log"),
            (_signed(change) if change is not None else "—", "aUEC this session", LOCAL_ONLY),
        ]
        sections: list[dict] = []

        # Performance: as the game sends it (Use telemetry, with Debug Info).
        perf = snap.perf if snap is not None else None
        if perf:
            vram = (f"{_num(perf.get('vram_mb'))} / {_num(perf.get('vram_budget_mb'))} MiB"
                    if perf.get("vram_mb") else "—")
            sections.append({"title": "Game performance", "tiles": [
                ("FPS", _num(perf.get("fps"), "{:.0f}"), "Frames per second, from the averaged frame time"),
                ("Frame time", _num(perf.get("frame_ms"), "{:.1f}", " ms"), "Averaged over recent frames"),
                ("GPU", _num(perf.get("gpu_ms"), "{:.1f}", " ms"), "GPU frame time"),
                ("Video memory", vram, "In use / the driver's budget"),
                ("Main thread", _num(perf.get("main_ms"), "{:.1f}", " ms"), "Without the wait for the GPU"),
                ("Render thread", _num(perf.get("render_ms"), "{:.1f}", " ms"), ""),
            ], "note": "Refreshed by the game about once a second."})
            server_ms = (f"{_num(perf.get('server_min_ms'), '{:.0f}')}–{_num(perf.get('server_max_ms'), '{:.0f}')} ms"
                         if perf.get("server_max_ms") else "—")
            sections.append({"title": "Server and connection", "tiles": [
                ("Server FPS", _num(perf.get("server_fps"), "{:.0f}"), "Mean frames per second of the game server"),
                ("Server frames", server_ms, "Shortest and longest server frame"),
                ("Hitches", _num(perf.get("server_hitches")), "Server frames longer than its time step"),
                ("Ping", _num(perf.get("ping_ms"), "{:.0f}", " ms"), "Round trip of the last ping"),
                ("Packet loss", _num(perf.get("packet_loss"), "{:.1f}", " %"), "Lost sent packets, recent window"),
                ("Data in", _rate(perf.get("net_in_bps")), ""),
                ("Data out", _rate(perf.get("net_out_bps")), ""),
                ("Shard", telemetry.shard_label(perf.get("shard") or tr.shard) or "—",
                 "Region, zone and instance, from the shard id (the game sends no shard name)"),
            ]})
        else:
            why = ("Turn on <b>Use telemetry</b> on the launch screen to see FPS, ping and server "
                   "performance here." if not on else
                   "Waiting for the game's telemetry: it starts with the next game launch after turning it on."
                   if snap is None else
                   "The game sends no performance data: turn on Game Telemetry Debug Info in game "
                   "(Options → Comms, FOIP, VR & Head Tracking).")
            sections.append({"title": "Performance", "tiles": [], "notice": why})

        if tr.balance is not None:
            sections.append({"title": "aUEC", "tiles": [
                ("Balance", f"{tr.balance:,}", "As the game sends it"),
                ("This session", _signed(change), "Now minus the first balance this session"),
                ("Came in", f"{tr.money_in:,}", "Every rise of the balance"),
                ("Went out", f"{tr.money_out:,}", "Every fall of the balance"),
            ], "note": LOCAL_ONLY})

        factions = [(w, f"+{n:,}") for w, g, n in tr.rep_rows() if not g]
        guilds = [(w, f"+{n:,}") for w, g, n in tr.rep_rows() if g]
        sections.append({"title": "Reputation this session", "tiles": [
            ("Faction rep", f"{sum(n for _w, g, n in tr.rep_rows() if not g):,}", "From completed missions (Game.log)"),
            ("Guild rep", f"{sum(n for _w, g, n in tr.rep_rows() if g):,}", "The guild share, from the mission database"),
        ], "lists": [{"title": "By faction", "rows": factions, "limit": None},
                     {"title": "By guild", "rows": guilds, "limit": None}],
            "note": "" if reading else "Turn on Live log to count missions and rep."})

        where = [("Ship", tr.ship or "—", ""), ("Location", stats.pretty(tr.location) if tr.location else "—", "")]
        if tr.crimestat is not None:
            where.append(("CrimeStat", str(tr.crimestat), "In the jurisdiction you're in, as the HUD shows it"))
        where.append(("Quantum jumps", str(tr.qt_jumps), ""))
        sections.append({"title": "Now", "tiles": where})
        return strip, sections

    def _render_live(self) -> None:
        if self.scope != "now" or not self.isVisible():
            return
        built = self._live_sections()
        self.set_data_chip("")
        if built is None:
            on = settings.current().gamelog_live_enabled or settings.current().telemetry_enabled
            self.show_empty("Not playing right now",
                            "This session fills in while Star Citizen runs." if on else
                            "Turn on Live log (and Use telemetry for performance and aUEC) on the launch "
                            "screen, then start the game.",
                            "Show the last session", lambda: (self.periods.set_value("last"), self._set_scope("last")))
            return
        strip, sections = built
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(12)
        v.addWidget(kit.StatStrip([(value, caption, hint) for value, caption, hint in strip]))
        cols = QHBoxLayout()
        cols.setSpacing(12)
        layouts = []
        for _ in range(self._columns):
            lay = QVBoxLayout()
            lay.setSpacing(12)
            layouts.append(lay)
            cols.addLayout(lay, stretch=1)
        for i, section in enumerate(sections):
            layouts[i % self._columns].addWidget(_SectionCard(section))
        for lay in layouts:
            lay.addStretch(1)
        v.addLayout(cols)
        v.addStretch(1)
        keep = self.scroll.verticalScrollBar().value()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(keep)
        self.show_content()

    @staticmethod
    def _rough_rows(section: dict) -> int:
        """Rough height of a card's lists, in rows, for placing the cards."""
        heights = []
        for lst in section.get("lists", []):
            n = len(lst["rows"])
            n = min(n, 6) if not lst.get("columns") else min(n, (lst.get("limit") or n) + 1) // 2 + 1
            heights.append(n + 1)
        if not heights:
            return 0
        return sum(heights)
