"""Craft Plans: build plans as a production line, the website's page in the launcher.

Left, the plans (tracked, new, completed). Right, the open plan: Mine (raw ore for the whole
plan at the refinery yield) → Refine (refined totals, filled by the ticks under the items) →
Craft (each item with its crafted pips and its materials to tick). Plans live in your account
(app.craftplans, synced by app.sync); the overlay's Craft tab shows the tracked one.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QBoxLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from app import craftplans
from app.theme import PALETTE
from app.ui import kit

STATE_TITLES = {"tracked": "TRACKED", "new": "NEW", "done": "COMPLETED"}
YIELDS = (50, 60, 70, 75, 80, 85, 90, 95, 100)
MAX_PIPS = 10


class _Check(QWidget):
    """A checkbox (rounded square) or a crafted pip (circle); a click emits `clicked`."""

    clicked = Signal()

    def __init__(self, on: bool, pip: bool = False, size: int = 16, colour: str = "success"):
        super().__init__()
        self.on, self.pip, self.colour = on, pip, PALETTE[colour]
        self.setFixedSize(QSize(size + 2, size + 2))
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            QTimer.singleShot(0, self.clicked.emit)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        on = QColor(self.colour)
        p.setPen(QPen(on if self.on else QColor(218, 197, 164, 90), 1.5))
        p.setBrush(on if self.on else Qt.NoBrush)
        if self.pip:
            p.drawEllipse(r)
            return
        p.drawRoundedRect(r, 4, 4)
        if self.on:
            p.setPen(QPen(QColor("#10200b"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygonF([QPointF(r.left() + r.width() * 0.25, r.center().y()),
                                      QPointF(r.left() + r.width() * 0.45, r.bottom() - r.height() * 0.28),
                                      QPointF(r.right() - r.width() * 0.22, r.top() + r.height() * 0.28)]))


class _Row(QFrame):
    """A clickable row (the whole row toggles, like the website)."""

    clicked = Signal()

    def __init__(self, click=None):
        super().__init__(objectName="CraftRow")
        self.setStyleSheet(f"#CraftRow {{ border-radius: 6px; }} #CraftRow:hover {{ background: {PALETTE['bg_hover']}; }}")
        self.h = QHBoxLayout(self)
        self.h.setContentsMargins(6, 4, 6, 4)
        self.h.setSpacing(8)
        if click:
            self.setCursor(Qt.PointingHandCursor)
            self.clicked.connect(click)
            self._click = True
        else:
            self._click = False

    def mouseReleaseEvent(self, event):
        if self._click and event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            QTimer.singleShot(0, self.clicked.emit)


def _ring(pct: int, colour: str) -> QLabel:
    lbl = kit.label(f"{pct}%", "CraftRing", align=Qt.AlignCenter)
    lbl.setFixedSize(46, 46)
    lbl.setStyleSheet(f"#CraftRing {{ border: 3px solid {PALETTE[colour] if pct else PALETTE['border_strong']};"
                      f" border-radius: 23px; font-weight: 700; color: {PALETTE['text_primary']}; }}")
    return lbl


def _column(title: str, sub: str, pct: int, colour: str) -> tuple[QFrame, QVBoxLayout]:
    col = kit.panel()
    v = QVBoxLayout(col)
    v.setContentsMargins(12, 12, 12, 12)
    v.setSpacing(2)
    head = QHBoxLayout()
    head.setSpacing(10)
    head.addWidget(_ring(pct, colour))
    t = QVBoxLayout()
    t.setSpacing(0)
    t.addWidget(kit.label(title, "CardTitle"))
    t.addWidget(kit.label(sub, "MutedText", wrap=True))
    head.addLayout(t, stretch=1)
    v.addLayout(head)
    v.addSpacing(8)
    return col, v


class _Head(QFrame):
    """The plan's title with its actions beside it, or under it when the pane is too narrow for one line
    (the window's minimum width): its minimum width is the two-line one, so it never widens the page."""

    def __init__(self):
        super().__init__(objectName="Panel")
        self.box = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.box.setContentsMargins(14, 10, 14, 10)
        self.box.setSpacing(10)
        self.top = QHBoxLayout()
        self.actions = QHBoxLayout()
        self.actions.setSpacing(10)
        self.box.addLayout(self.top, stretch=1)
        self.box.addLayout(self.actions)

    def _one_line(self) -> int:
        m = self.box.contentsMargins()
        return (self.top.sizeHint().width() + self.actions.sizeHint().width() + self.box.spacing()
                + m.left() + m.right())

    def minimumSizeHint(self) -> QSize:
        m = self.box.contentsMargins()
        width = max(self.top.minimumSize().width(), self.actions.sizeHint().width()) + m.left() + m.right()
        return QSize(width, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        wanted = QBoxLayout.LeftToRight if event.size().width() >= self._one_line() else QBoxLayout.TopToBottom
        if self.box.direction() != wanted:
            self.box.setDirection(wanted)
            if wanted == QBoxLayout.TopToBottom:
                self.actions.insertStretch(0, 1)
            else:
                self.actions.takeAt(0)
        super().resizeEvent(event)


class CraftView(kit.ToolPage):
    def __init__(self, parent=None):
        super().__init__("craft", "Craft Plans",
                         "Plan a build: the ore to mine, what each item needs; the overlay shows the one you track",
                         web_url="https://sc-toolbox.com/app/craft", filters=False, parent=parent)
        self.sync = None
        self.plan_id: str | None = None
        self.add_action(kit.button("New plan", "primary", self._new_plan))
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(4)
        side = QWidget()
        side.setFixedWidth(240)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addLayout(self.list_box)
        sv.addStretch(1)
        side_scroll = kit.scroll_area()
        side_scroll.setWidget(side)
        side_scroll.setFixedWidth(252)
        h.addWidget(side_scroll)
        self.main_scroll = kit.scroll_area()
        h.addWidget(self.main_scroll, stretch=1)
        self.set_content(root)

    def attach_sync(self, sync) -> None:
        self.sync = sync
        sync.craftplans_updated.connect(lambda: self.isVisible() and self._render())

    def activate(self) -> None:
        if self.sync is not None:
            self.sync.request("craftplans")
        self._render()

    def focus_on(self, plan_id) -> None:
        self.plan_id = plan_id
        self._render()

    # -- edits ----------------------------------------------------------------------------
    def _edit(self, fn) -> None:
        plan = self._plan()
        if plan is None:
            return
        try:
            fn(plan)
        except PermissionError as exc:
            QMessageBox.information(self, "Craft Plans", str(exc))
        self._render()

    def _new_plan(self) -> None:
        if not craftplans.read().account:
            QMessageBox.information(self, "Craft Plans", "Sign in and turn on Sync online to keep build plans.")
            return
        name, ok = QInputDialog.getText(self, "New build plan", "Name")
        if ok and name.strip():
            try:
                self.plan_id = craftplans.save(craftplans.Plan(name=name.strip()[:80])).id
            except PermissionError as exc:
                QMessageBox.information(self, "Craft Plans", str(exc))
            self._render()

    def _rename(self) -> None:
        plan = self._plan()
        if plan is None:
            return
        name, ok = QInputDialog.getText(self, "Rename build plan", "Name", text=plan.name)
        if ok and name.strip():
            from dataclasses import replace
            self._edit(lambda p: craftplans.save(replace(p, name=name.strip()[:80])))

    def _delete(self) -> None:
        plan = self._plan()
        if plan and QMessageBox.question(self, "Delete build plan",
                                         f"Delete {plan.name}? It goes here, in the overlay and online.") \
                == QMessageBox.Yes:
            craftplans.remove(plan.id)
            self.plan_id = None
            self._render()

    def _set_yield(self, value: int) -> None:
        from dataclasses import replace
        self._edit(lambda p: craftplans.save(replace(p, yield_pct=value)))

    def _set_qty(self, item_id: str, qty: int) -> None:
        from dataclasses import replace
        qty = max(1, min(craftplans.MAX_QTY, qty))
        self._edit(lambda p: craftplans.save(replace(p, items=[
            {**i, "qty": qty, "done": min(i["done"], qty)} if i["id"] == item_id else i for i in p.items])))

    def _remove_item(self, item_id: str) -> None:
        from dataclasses import replace
        self._edit(lambda p: craftplans.save(replace(p, items=[i for i in p.items if i["id"] != item_id])))

    def _add_blueprint(self, key: str) -> None:
        from dataclasses import replace

        def add(p):
            line = next((i for i in p.items if i["blueprint"] == key), None)
            items = ([{**i, "qty": min(craftplans.MAX_QTY, i["qty"] + 1)} if i is line else i for i in p.items]
                     if line else [*p.items, craftplans.new_item(key)])
            return craftplans.save(replace(p, items=items))
        self._edit(add)

    # -- drawing ----------------------------------------------------------------------------
    def _plan(self) -> craftplans.Plan | None:
        plans = craftplans.plans()
        plan = next((p for p in plans if p.id == self.plan_id), None) or (plans[0] if plans else None)
        self.plan_id = plan.id if plan else None
        return plan

    def _render(self) -> None:
        if not craftplans.read().account:
            self.show_empty("Sign in to plan builds",
                            "Build plans live in your account, so the website, the launcher and the overlay "
                            "share them. Sign in (top right) and turn on Sync online.")
            return
        self.show_content()
        plans = craftplans.plans()
        plan = self._plan()
        kit.clear_layout(self.list_box)
        for state in ("tracked", "new", "done"):
            group = [p for p in plans if p.state == state]
            if not group:
                continue
            self.list_box.addWidget(kit.caps(STATE_TITLES[state]))
            for p in group:
                self.list_box.addWidget(self._plan_button(p, p.id == self.plan_id))
        if not plans:
            self.list_box.addWidget(kit.label("No plans yet. Choose New plan, or add blueprints on "
                                              "sc-toolbox.com.", "MutedText", wrap=True))
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        if plan is None:
            v.addWidget(kit.EmptyState("Plan a build, then tick it off in game",
                                       "A plan lists what to craft. It works out the ore to mine and what each item "
                                       "needs; the overlay shows the plan you track."))
        else:
            v.addWidget(self._head(plan))
            v.addLayout(self._line(plan))
            v.addWidget(self._adder(plan))
        v.addStretch(1)
        old = self.main_scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.main_scroll.setWidget(page)

    def _plan_button(self, p: craftplans.Plan, selected: bool) -> QPushButton:
        qty = sum(i["qty"] for i in p.items)
        done = sum(i["done"] for i in p.items)
        pct = round(done / qty * 100) if qty else 0
        b = QPushButton(f"{p.name}\n{qty} item{'s' if qty != 1 else ''} · {pct}% crafted", objectName="CraftPlanButton")
        b.setCheckable(True)
        b.setChecked(selected)
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet(
            f"#CraftPlanButton {{ text-align: left; padding: 8px 10px; border-radius: 8px; border: 1px solid transparent;"
            f" background: transparent; color: {PALETTE['text_primary']}; }}"
            f"#CraftPlanButton:hover {{ background: {PALETTE['bg_hover']}; }}"
            f"#CraftPlanButton:checked {{ background: {PALETTE['accent_soft']}; border-color: {PALETTE['accent_dim']}; }}")
        b.clicked.connect(lambda _c=False, pid=p.id: self.focus_on(pid))
        return b

    def _head(self, plan: craftplans.Plan) -> QWidget:
        w = _Head()
        t = QVBoxLayout()
        t.setSpacing(0)
        t.addWidget(kit.caps(f"Build plan · {STATE_TITLES[plan.state]}"))
        title = kit.label(plan.name, "PageTitle")
        title.setMinimumWidth(1)
        t.addWidget(title)
        w.top.addLayout(t, stretch=1)
        h = w.actions
        h.addWidget(kit.caps("Refinery yield"))
        yields = kit.Dropdown(marks=False)
        for y in YIELDS:
            yields.addItem(f"{y}%", y)
        yields.setCurrentIndex(YIELDS.index(plan.yield_pct) if plan.yield_pct in YIELDS else YIELDS.index(75))
        yields.activated.connect(lambda i: self._set_yield(YIELDS[i]))
        h.addWidget(yields)
        if plan.state == "new":
            h.addWidget(kit.button("Track in overlay", "primary", lambda: self._edit(
                lambda p: craftplans.set_state(p, "tracked"))))
        elif plan.state == "tracked":
            h.addWidget(kit.button("Stop tracking", "secondary", lambda: self._edit(
                lambda p: craftplans.set_state(p, "new"))))
        if plan.state != "done":
            h.addWidget(kit.button("Close plan", "secondary", lambda: self._edit(
                lambda p: craftplans.set_state(p, "done"))))
        else:
            h.addWidget(kit.button("Reopen", "secondary", lambda: self._edit(
                lambda p: craftplans.set_state(p, "new"))))
        h.addWidget(kit.button("Rename", "ghost", self._rename))
        h.addWidget(kit.button("Delete", "ghost", self._delete))
        return w

    def _line(self, plan: craftplans.Plan) -> QHBoxLayout:
        view = craftplans.view(plan)
        line = QHBoxLayout()
        line.setSpacing(10)
        if not plan.items:
            line.addWidget(kit.EmptyState("Nothing to build yet", "Add blueprints below."))
            return line
        if not craftplans.blueprints():
            line.addWidget(kit.EmptyState("Fetching the blueprint list",
                                          "It comes with the next sync (Sync online needs to be on)."))
            return line

        mine, mv = _column("Mine", f"Raw ore at {plan.yield_pct}% yield", view["progress"]["mine"], "hue_industry")
        for m in view["mine"]:
            mv.addWidget(self._tick_row(m["ticked"], m["name"], f"≈ {craftplans.scu(m['raw'])}",
                                        lambda n=m["name"]: self._edit(lambda p: craftplans.toggle_ore(p, n))))
        if view["gather"]:
            mv.addSpacing(6)
            mv.addWidget(kit.caps("Gather"))
            for g in view["gather"]:
                mv.addWidget(self._tick_row(g["ticked"], f"◆ {g['name']}", f"× {g['qty']}",
                                            lambda n=g["name"]: self._edit(lambda p: craftplans.toggle_ore(p, n)),
                                            colour=PALETTE["hue_nyx"]))
        mv.addWidget(kit.label("Estimate: refined ÷ yield. Tick an ore once you've mined enough.", "MutedText",
                               wrap=True))
        mv.addStretch(1)

        refine, rv = _column("Refine", "Refined material for the whole plan", view["progress"]["refine"], "info")
        for r in view["refine"]:
            row = _Row()
            name = kit.label(r["name"], "MutedText" if r["have"] >= r["scu"] else "BodyText")
            name.setMinimumWidth(name.sizeHint().width())   # a narrow column shrinks the bar, not the name
            row.h.addWidget(name, stretch=1)
            bar = kit.Bar(min(1.0, r["have"] / r["scu"]) if r["scu"] else 0, PALETTE["info"], 50, 5)
            bar.setMinimumWidth(12)
            bar.setMaximumWidth(50)
            bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            row.h.addWidget(bar, stretch=1)
            row.h.addWidget(kit.label(craftplans.scu(r["scu"]), "MutedText"))
            rv.addWidget(row)
        rv.addWidget(kit.label("Fills as you tick materials under each item.", "MutedText", wrap=True))
        rv.addStretch(1)

        craft, cv = _column("Craft", f"{sum(i['qty'] for i in plan.items)} items", view["progress"]["craft"], "success")
        for ln in view["lines"]:
            cv.addWidget(self._item_card(ln))
        cv.addStretch(1)

        for col, stretch in ((mine, 2), (refine, 2), (craft, 3)):
            line.addWidget(col, stretch=stretch, alignment=Qt.AlignTop)
        return line

    def _tick_row(self, on: bool, name: str, amount: str, slot, colour: str = "") -> _Row:
        row = _Row(slot)
        check = _Check(on)
        check.clicked.connect(slot)
        row.h.addWidget(check)
        lbl = kit.label(name, "MutedText" if on else "BodyText")
        f = lbl.font()
        f.setStrikeOut(on)
        lbl.setFont(f)
        lbl.setMinimumWidth(lbl.sizeHint().width())
        if colour and not on:
            lbl.setStyleSheet(f"color: {colour};")
        row.h.addWidget(lbl, stretch=1)
        row.h.addWidget(kit.label(amount, "MutedText"))
        return row

    def _item_card(self, ln: dict) -> QFrame:
        item = ln["item"]
        card = kit.panel("PanelInner")
        card.setStyleSheet(f"#PanelInner {{ border: 1px solid {PALETTE['success'] if item['done'] >= item['qty'] else PALETTE['border']};"
                           f" border-radius: 10px; background: rgba(0,0,0,0.15); }}")
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(4)
        top = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(0)
        title = kit.label(ln["name"], "CardTitle", wrap=True)
        names.addWidget(title)
        bp = ln["blueprint"]
        meta = " · ".join(x for x in (bp.get("size") or "",
                                      f"{round((bp.get('seconds') or 0) / 60)} min each" if bp.get("seconds") else "")
                          if x)
        if meta:
            names.addWidget(kit.label(meta, "MutedText"))
        top.addLayout(names, stretch=1)
        if item["qty"] <= MAX_PIPS:
            for n in range(1, item["qty"] + 1):
                pip = _Check(n <= item["done"], pip=True, size=14)
                pip.clicked.connect(lambda n=n, i=item: self._edit(
                    lambda p: craftplans.set_done(p, i["id"], n - 1 if n == i["done"] else n)))
                top.addWidget(pip)
        else:
            top.addWidget(kit.button("−", "ghost", lambda i=item: self._edit(
                lambda p: craftplans.set_done(p, i["id"], i["done"] - 1))))
            top.addWidget(kit.label(f"{item['done']} / {item['qty']}", "CardTitle"))
            top.addWidget(kit.button("+", "ghost", lambda i=item: self._edit(
                lambda p: craftplans.set_done(p, i["id"], i["done"] + 1))))
        v.addLayout(top)
        for idx, n in enumerate(ln["needs"]):
            amount = f"× {n['qty']}" if n["gathered"] else craftplans.scu(n["scu"])
            row = self._tick_row(n["have"], n["name"], amount,
                                 lambda idx=idx, i=item: self._edit(lambda p: craftplans.toggle_mat(p, i["id"], idx)),
                                 colour=PALETTE["hue_nyx"] if n["gathered"] else "")
            row.h.setContentsMargins(14, 2, 6, 2)
            v.addWidget(row)
        tools = QHBoxLayout()
        tools.addWidget(kit.label("How many", "MutedText"))
        tools.addWidget(kit.button("−", "ghost", lambda i=item: self._set_qty(i["id"], i["qty"] - 1)))
        tools.addWidget(kit.label(str(item["qty"]), "BodyText"))
        tools.addWidget(kit.button("+", "ghost", lambda i=item: self._set_qty(i["id"], i["qty"] + 1)))
        tools.addStretch(1)
        tools.addWidget(kit.button("Remove", "ghost", lambda i=item: self._remove_item(i["id"])))
        v.addLayout(tools)
        return card

    def _adder(self, plan: craftplans.Plan) -> QWidget:
        box = kit.Section("Add a blueprint")
        search = kit.SearchField("Search blueprints by name")
        box.add(search)
        results = QVBoxLayout()
        results.setSpacing(2)
        box.v.addLayout(results)

        def update(text: str) -> None:
            kit.clear_layout(results)
            q = text.strip().lower()
            if len(q) < 2:
                return
            hits = [(k, b) for k, b in craftplans.blueprints().items() if q in b.get("name", "").lower()][:8]
            for key, b in hits:
                row = _Row(lambda k=key: self._add_blueprint(k))
                row.h.addWidget(kit.label(b["name"], "BodyText"), stretch=1)
                row.h.addWidget(kit.label("+ Add", "StrongText"))
                results.addWidget(row)
            if not hits:
                results.addWidget(kit.label("No blueprint by that name.", "MutedText"))
        search.textChanged.connect(update)
        return box
