"""The overlay's Craft tab: your tracked build plans (app.craftplans), ticked off in game.

Vertical panel: the plan's progress (mine, refine, craft), the raw ore to mine as a checklist
(gems and items to gather under it), then each item with its crafted count as diamond pips
and its materials to tick underneath. The band: Craft plan | Mine | Refine | Craft next.

Ticks save to the plan file at once and tell the launcher (IPC "craftplans-changed"), which
syncs them; the launcher's "craftplans-updated" (after a sync brought changes) re-reads it.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app import craftplans, ipc
from app.theme import PALETTE
from app.ui.overlay_band import (BandColumn, Clickable, DropList, ROW_H, _BandBody, _bar, _big, _close_drop, _drop,
                                 _fixed, _row, fill)
from app.ui.overlay_panels import _ScrollPanel, _combo

MAX_PIPS = 10            # more than this: "4 / 12" with − and +
FRESH_MS = 60_000        # while the tab shows: ask the launcher for website edits this often


# -- small parts ------------------------------------------------------------------------------
class Tick(QWidget):
    """A visor checkbox (square) or a crafted pip (diamond); clicking emits `clicked`."""

    clicked = Signal()

    def __init__(self, on: bool, diamond: bool = False, size: int = 13, parent=None):
        super().__init__(parent)
        self.on, self.diamond = on, diamond
        self.setFixedSize(QSize(size + 4, size + 4))
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            QTimer.singleShot(0, self.clicked.emit)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hud = QColor(PALETTE["hud"])
        edge = QColor(hud)
        edge.setAlphaF(1.0 if self.on else 0.55)
        p.setPen(QPen(edge, 1.5))
        p.setBrush(hud if self.on else Qt.NoBrush)
        r = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
        if self.diamond:
            c = r.center()
            h = r.width() / 2
            p.drawPolygon(QPolygonF([QPointF(c.x(), c.y() - h), QPointF(c.x() + h, c.y()),
                                     QPointF(c.x(), c.y() + h), QPointF(c.x() - h, c.y())]))
            return
        p.drawRect(r)
        if self.on:
            p.setPen(QPen(QColor("#06222a"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygonF([QPointF(r.left() + r.width() * 0.22, r.center().y()),
                                      QPointF(r.left() + r.width() * 0.43, r.bottom() - r.height() * 0.25),
                                      QPointF(r.right() - r.width() * 0.18, r.top() + r.height() * 0.25)]))


def _tick(on: bool, slot, diamond: bool = False) -> Tick:
    t = Tick(on, diamond)
    t.clicked.connect(slot)
    return t


def _pips(item: dict, set_done) -> QWidget:
    """The crafted count: one diamond per item (click the n-th: n crafted; the last lit again: one
    fewer), or "done / qty" with − and + for long runs."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(2)
    qty, done = item["qty"], item["done"]
    if qty <= MAX_PIPS:
        for n in range(1, qty + 1):
            h.addWidget(_tick(n <= done, lambda n=n: set_done(n - 1 if n == done else n), diamond=True))
        return w
    for text, delta in (("−", -1), (None, 0), ("+", 1)):
        if text is None:
            h.addWidget(_fixed(f"{done} / {qty}", "BandNum"))
            continue
        b = Clickable("BandRow")
        b.setFixedSize(QSize(18, ROW_H))
        bl = QHBoxLayout(b)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QLabel(text, objectName="BandLink"), alignment=Qt.AlignCenter)
        b.clicked.connect(lambda d=delta: set_done(done + d))
        h.addWidget(b)
    return w


# -- the vertical panel ---------------------------------------------------------------------
class CraftPanel(_ScrollPanel):
    """The tracked plan(s), to tick off. Several tracked: a drop-down on top picks the one shown
    (a list, so 30 plans work as well as 2)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.plan_id: str | None = None
        v = self.layout_
        self.picker = _combo()
        self.picker.activated.connect(lambda i: self._on_pick(self.picker.itemData(i)))
        self.picker.hide()
        v.addWidget(self.picker)
        self._add_scroll()
        self._fresh = QTimer(self, interval=FRESH_MS, timeout=self._ask_fresh)

    # -- data ---------------------------------------------------------------------------
    def activate(self) -> None:
        craftplans.forget_cache()
        self._render()
        self._ask_fresh()
        self._fresh.start()

    def _ask_fresh(self) -> None:
        """A plan made or changed on the website shows within a minute, not at the next 5-min poll."""
        if not self.isVisible() and self._fresh.isActive():
            self._fresh.stop()
            return
        ipc.send(ipc.MAIN, "craftplans-refresh")

    def reload(self) -> None:
        """The launcher synced changes in (IPC craftplans-updated)."""
        craftplans.forget_cache()
        if self.isVisible():
            self._render()

    def _plans(self) -> list[craftplans.Plan]:
        return craftplans.tracked()

    def _plan(self) -> craftplans.Plan | None:
        plans = self._plans()
        plan = next((p for p in plans if p.id == self.plan_id), None) or (plans[0] if plans else None)
        self.plan_id = plan.id if plan else None
        return plan

    def _on_pick(self, plan_id) -> None:
        if plan_id is None:
            return
        self.plan_id = plan_id
        self._render()

    def _empty_reason(self) -> tuple[str, str] | None:
        if craftplans.read().account == "":
            return ("Sign in to the launcher and turn on Sync online: build plans live in your account.",
                    "NOT SIGNED IN")
        if not self._plans():
            return ("Make a build plan in the launcher's Craft Plans or on sc-toolbox.com, then choose "
                    "Track in overlay.", "NO TRACKED PLAN")
        if not craftplans.blueprints():
            return ("The launcher fetches the blueprint list on its next sync: open it while online.",
                    "NO BLUEPRINT DATA YET")
        return None

    # -- edits (save, tell the launcher, show) --------------------------------------------
    def _edit(self, fn) -> None:
        plan = self._plan()
        if plan is None:
            return
        try:
            fn(plan)
        except PermissionError:
            return
        ipc.send(ipc.MAIN, "craftplans-changed")
        self._render()

    def set_done(self, item_id: str, done: int) -> None:
        self._edit(lambda p: craftplans.set_done(p, item_id, done))

    def toggle_mat(self, item_id: str, index: int) -> None:
        self._edit(lambda p: craftplans.toggle_mat(p, item_id, index))

    def toggle_ore(self, name: str) -> None:
        self._edit(lambda p: craftplans.toggle_ore(p, name))

    # -- drawing ----------------------------------------------------------------------------
    def _sync_picker(self) -> None:
        plans = self._plans()
        self.picker.blockSignals(True)
        self.picker.clear()
        for p in plans:
            self.picker.addItem(p.name, p.id)
        self.picker.setCurrentIndex(max(0, self.picker.findData(self.plan_id)))
        self.picker.blockSignals(False)
        self.picker.setVisible(len(plans) > 1)

    def _render(self) -> None:
        reason = self._empty_reason()
        if reason:
            self.picker.hide()
            self._message(*reason)
            return
        plan = self._plan()
        self._sync_picker()
        view = craftplans.view(plan)
        v = self._new_page()
        if len(self._plans()) < 2:          # several: the drop-down above shows the name
            v.addWidget(QLabel(html.escape(plan.name), objectName="BandStrong"))
        prog = QHBoxLayout()
        prog.setSpacing(10)
        for name, key, colour in (("MINE", "mine", PALETTE["hue_industry"]), ("REFINE", "refine", PALETTE["info"]),
                                  ("CRAFT", "craft", PALETTE["hud"])):
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(_fixed(f"{name}  {view['progress'][key]}%", "BandColLabel"))
            box.addWidget(_bar(view["progress"][key] / 100, colour))
            prog.addLayout(box, stretch=1)
        v.addLayout(prog)
        v.addSpacing(4)
        v.addWidget(_fixed(f"MINE · RAW ORE AT {plan.yield_pct}% YIELD", "BandColLabel"))
        for m in view["mine"]:
            v.addWidget(self._ore_row(m))
        if view["gather"]:
            v.addWidget(_fixed("GATHER", "BandColLabel"))
            for g in view["gather"]:
                v.addWidget(self._ore_row(g))
        v.addSpacing(4)
        v.addWidget(_fixed("CRAFT", "BandColLabel"))
        for line in view["lines"]:
            v.addWidget(self._item_row(line))
            for i, n in enumerate(line["needs"]):
                v.addWidget(self._mat_row(line["item"]["id"], i, n, indent=22))
        v.addStretch(1)

    def _ore_row(self, m: dict) -> QFrame:
        gem = "raw" not in m
        amount = f"× {m['qty']}" if gem else f"≈ {craftplans.scu(m['raw'])}"
        return _row(_tick(m["ticked"], lambda n=m["name"]: self.toggle_ore(n)),
                    (("◆ " if gem else "") + m["name"], "BandMuted" if m["ticked"] else "BandLine"),
                    _fixed(amount, "BandMuted" if m["ticked"] else "BandSecondary"),
                    click=lambda n=m["name"]: self.toggle_ore(n))

    def _item_row(self, line: dict) -> QFrame:
        item = line["item"]
        done = item["done"] >= item["qty"]
        return _row((line["name"], "BandMuted" if done else "BandStrong"),
                    _pips(item, lambda d, i=item["id"]: self.set_done(i, d)), height=ROW_H + 4)

    def _mat_row(self, item_id: str, index: int, n: dict, indent: int = 0) -> QFrame:
        amount = f"× {n['qty']}" if n["gathered"] else craftplans.scu(n["scu"])
        row = _row(_tick(n["have"], lambda: self.toggle_mat(item_id, index)),
                   (n["name"], "BandMuted" if n["have"] else "BandSecondary"),
                   _fixed(amount, "BandMuted"), click=lambda: self.toggle_mat(item_id, index))
        row.layout().setContentsMargins(indent, 0, 4, 0)
        return row


# -- the band ----------------------------------------------------------------------------------
class CraftBand(_BandBody, CraftPanel):
    def __init__(self, parent=None):
        CraftPanel.__init__(self, parent)
        self.c_plan = BandColumn("CRAFT PLAN", weight=2, priority=1)
        self.c_mine = BandColumn("MINE", weight=3, priority=2)
        self.c_refine = BandColumn("REFINE", weight=3, priority=3)
        self.c_craft = BandColumn("CRAFT NEXT", weight=3, priority=1)
        self._band_setup([self.c_plan, self.c_mine, self.c_refine, self.c_craft])

    def _band_render(self) -> None:
        if self.isVisible():
            self._render()

    def _render(self) -> None:
        reason = self._empty_reason()
        if reason:
            self.show_message(reason[0], reason[1])
            return
        self.show_columns()
        plan = self._plan()
        view = craftplans.view(plan)
        plans = self._plans()

        v = self.c_plan.body()
        if len(plans) > 1:      # on the title line, like "+n more ▾": the list drops below the band
            self.c_plan.set_more(f"{len(plans)} PLANS ▾", self._plan_drop)
        v.addWidget(_row((plan.name, "BandStrong")))
        qty = sum(i["qty"] for i in plan.items)
        done = sum(i["done"] for i in plan.items)
        v.addWidget(_big(f"{done}/{qty}", "crafted"))
        v.addWidget(_row((f"Mine {view['progress']['mine']}% · Refine {view['progress']['refine']}%",
                          "BandMuted")))
        v.addStretch(1)

        ores = [(lambda m=m: self._ore_row(m)) for m in view["mine"] + view["gather"]]
        fill(self.c_mine, ores, "MINE", "Nothing to mine")
        self.c_mine.set_title(f"MINE · {plan.yield_pct}% YIELD")

        mats = [(lambda line=line, i=i, n=n: self._mat_row(line["item"]["id"], i,
                                                           {**n, "name": f"{n['name']} · {line['name']}"}))
                for line in view["lines"] for i, n in enumerate(line["needs"]) if not n["have"]]
        fill(self.c_refine, mats, "REFINE", "All materials in hand")

        todo = [line for line in view["lines"] if line["item"]["done"] < line["item"]["qty"]]
        fill(self.c_craft, [(lambda line=line: self._item_row(line)) for line in todo], "CRAFT NEXT",
             "Everything crafted")

    def _plan_drop(self) -> None:
        """Every tracked plan, the shown one marked; picking one shows it."""
        drop = DropList("TRACKED PLANS")
        for p in self._plans():
            qty = sum(i["qty"] for i in p.items)
            done = sum(i["done"] for i in p.items)
            drop.rows.addWidget(_row((p.name, "BandStrong" if p.id == self.plan_id else "BandLine"),
                                     _fixed(f"{done}/{qty} crafted", "BandMuted"),
                                     click=lambda pid=p.id: self._pick_plan(pid), selected=p.id == self.plan_id))
        drop.rows.addStretch(1)
        _drop(self.c_plan, drop, drop.want_height())

    def _pick_plan(self, plan_id: str) -> None:
        self.plan_id = plan_id
        _close_drop(self)
        self._render()

    def summary(self) -> str:
        plan = self._plan()
        if plan is None:
            return ""
        qty = sum(i["qty"] for i in plan.items)
        done = sum(i["done"] for i in plan.items)
        return f"<b>{html.escape(plan.name)}</b> · {done}/{qty} crafted"
