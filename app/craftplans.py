"""Build plans (Craft Plans): blueprints to craft and how far along each is, made on
sc-toolbox.com or here, ticked off here or in the overlay.

A plan: {id, name, state (new | tracked | done), yield (refinery %), items: [{id, blueprint
(the website's blueprint key), qty, done, mats: [bool per recipe material]}], ores: [resource
names ticked in the Mine list], updated_at (Unix ms), deleted}. The plan keeps only keys and
ticks; names, materials and the ore to mine come from the blueprint summaries (blueprints(),
the website's public /data/blueprints, cached here so the overlay works offline).

Plans belong to an account (craftplans-<account id>.json, with the sync state `rev` and
`synced_ms`, as in app.loadouts); app.sync keeps them in step with sc-toolbox.com, newer edit
wins per plan, removals kept as tombstones until the service has them.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from app import config
from app.hangar import now_ms

STATES = ("new", "tracked", "done")
MAX_PLANS = 200                  # the service's limits
MAX_ITEMS = 100
MAX_QTY = 99
BLUEPRINTS_FILE = config.DATA_DIR / "craft-blueprints.json"
CONTENT = ("name", "state", "yield_pct", "items", "ores")


@dataclass
class Plan:
    name: str
    state: str = "new"
    yield_pct: int = 75
    items: list = field(default_factory=list)   # [{id, blueprint, qty, done, mats}]
    ores: list = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    updated_at: int = 0
    deleted: bool = False

    def content(self) -> tuple:
        return tuple(json.dumps(getattr(self, f), sort_keys=True) for f in CONTENT)


@dataclass
class Store:
    path: Path
    plans: list[Plan] = field(default_factory=list)    # tombstones included
    account: str = ""
    rev: int = 0
    synced_ms: int = 0

    def live(self) -> list[Plan]:
        return [p for p in self.plans if not p.deleted]

    def pending(self) -> list[Plan]:
        return [p for p in self.plans if p.updated_at > self.synced_ms]


def _item(raw) -> dict | None:
    if not isinstance(raw, dict) or not raw.get("id") or not raw.get("blueprint"):
        return None
    try:
        qty = max(1, min(MAX_QTY, int(raw.get("qty") or 1)))
        done = max(0, min(qty, int(raw.get("done") or 0)))
    except (TypeError, ValueError):
        return None
    mats = [bool(m) for m in raw.get("mats") or [] if isinstance(m, bool)]
    return {"id": str(raw["id"]), "blueprint": str(raw["blueprint"]), "qty": qty, "done": done, "mats": mats}


def plan_from(raw: dict) -> Plan | None:
    """A plan from the file (snake_case) or the service (camelCase, ISO time: converted by app.sync)."""
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    state = raw.get("state") if raw.get("state") in STATES else "new"
    try:
        yield_pct = max(10, min(100, int(raw.get("yield_pct") or raw.get("yield") or 75)))
    except (TypeError, ValueError):
        yield_pct = 75
    return Plan(name=str(raw.get("name") or ""), state=state, yield_pct=yield_pct,
                items=[i for i in (_item(x) for x in raw.get("items") or []) if i],
                ores=[str(o) for o in raw.get("ores") or [] if isinstance(o, str) and o.strip()],
                id=str(raw["id"]), updated_at=int(raw.get("updated_at") or 0), deleted=bool(raw.get("deleted")))


# -- the file -------------------------------------------------------------------------
_active: str | None = None
_listeners: list = []


def set_active(account: str | None) -> None:
    global _active
    _active = account or None


def active() -> str | None:
    return _active


def path_for(account: str) -> Path:
    return config.DATA_DIR / f"craftplans-{account}.json"


def _account() -> str | None:
    """The launcher sets the signed-in account; the overlay (its own process) reads the saved profile."""
    if _active:
        return _active
    from app import portal

    profile = portal.load_profile()
    return profile.account_id if profile is not None and profile.account_id else None


def read(account: str | None = None) -> Store:
    account = account if account is not None else _account()
    if not account:
        return Store(Path(), account="")
    path = path_for(account)
    store = Store(path, account=account)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return store
    if not isinstance(raw, dict):
        return store
    store.plans = [p for p in (plan_from(i) for i in raw.get("plans", [])) if p is not None]
    store.rev = int(raw.get("rev") or 0)
    store.synced_ms = int(raw.get("synced_ms") or 0)
    return store


def write(store: Store) -> None:
    if not store.account:
        return
    store.path.parent.mkdir(parents=True, exist_ok=True)
    tmp = store.path.with_suffix(".tmp")
    data = {"version": 1, "account": store.account, "rev": store.rev, "synced_ms": store.synced_ms,
            "plans": [asdict(p) for p in store.plans]}
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(store.path)


def on_change(callback) -> None:
    """`callback()` after every local save (app.sync syncs soon after)."""
    _listeners.append(callback)


def _changed() -> None:
    for callback in list(_listeners):
        try:
            callback()
        except Exception:
            pass


# -- what the launcher and the overlay work on ------------------------------------------
def plans() -> list[Plan]:
    """Live plans: tracked first, then new, then completed; newest edit first within each."""
    order = {s: i for i, s in enumerate(("tracked", "new", "done"))}
    return sorted(read().live(), key=lambda p: (order.get(p.state, 9), -p.updated_at))


def tracked() -> list[Plan]:
    return [p for p in plans() if p.state == "tracked"]


def get(plan_id: str) -> Plan | None:
    return next((p for p in read().live() if p.id == plan_id), None)


def save(plan: Plan) -> Plan:
    """Adds or updates one plan; a changed one gets a new `updated_at`. Returns it as saved."""
    store = read()
    if not store.account:
        raise PermissionError("Sign in to keep build plans.")
    i = next((n for n, p in enumerate(store.plans) if p.id == plan.id), None)
    before = store.plans[i] if i is not None else None
    if before is not None and not before.deleted and before.content() == plan.content():
        return before
    if before is None and len(store.live()) >= MAX_PLANS:
        raise PermissionError(f"You can keep at most {MAX_PLANS} build plans.")
    saved = replace(plan, updated_at=max(now_ms(), (before.updated_at + 1) if before else 0), deleted=False)
    if i is None:
        store.plans.append(saved)
    else:
        store.plans[i] = saved
    write(store)
    _changed()
    return saved


def remove(plan_id: str) -> None:
    store = read()
    for i, p in enumerate(store.plans):
        if p.id == plan_id and not p.deleted:
            store.plans[i] = replace(p, deleted=True, updated_at=max(now_ms(), p.updated_at + 1))
            write(store)
            _changed()
            return


def new_item(blueprint: str, qty: int = 1) -> dict:
    return {"id": uuid.uuid4().hex[:8], "blueprint": blueprint, "qty": qty, "done": 0, "mats": []}


# -- edits (each saves the plan) --------------------------------------------------------
def _edit_item(plan: Plan, item_id: str, fn) -> Plan:
    return save(replace(plan, items=[fn(dict(i)) if i["id"] == item_id else i for i in plan.items]))


def set_done(plan: Plan, item_id: str, done: int) -> Plan:
    return _edit_item(plan, item_id, lambda i: {**i, "done": max(0, min(i["qty"], done))})


def toggle_mat(plan: Plan, item_id: str, index: int) -> Plan:
    def flip(i: dict) -> dict:
        mats = list(i.get("mats") or [])
        mats += [False] * (index + 1 - len(mats))
        mats[index] = not mats[index]
        return {**i, "mats": mats}
    return _edit_item(plan, item_id, flip)


def toggle_ore(plan: Plan, name: str) -> Plan:
    ores = [o for o in plan.ores if o != name] if name in plan.ores else [*plan.ores, name]
    return save(replace(plan, ores=ores))


def set_state(plan: Plan, state: str) -> Plan:
    return save(replace(plan, state=state)) if state in STATES else plan


# -- blueprint summaries (from the website; cached) ---------------------------------------
_blueprints: dict | None = None


def blueprints() -> dict[str, dict]:
    """Blueprint key → {name, type, size, seconds, materials: [{name, scu?|qty?}]} (cached copy)."""
    global _blueprints
    if _blueprints is None:
        try:
            raw = json.loads(BLUEPRINTS_FILE.read_text(encoding="utf-8"))
            _blueprints = raw.get("blueprints", {}) if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            _blueprints = {}
    return _blueprints


def blueprints_version() -> str:
    try:
        return str(json.loads(BLUEPRINTS_FILE.read_text(encoding="utf-8")).get("version") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def store_blueprints(version: str, summaries: list[dict]) -> None:
    """Keeps what plans need of the website's blueprint dataset."""
    global _blueprints
    keep = {}
    for b in summaries:
        if not isinstance(b, dict) or not b.get("key"):
            continue
        keep[str(b["key"])] = {
            "name": str(b.get("name") or ""), "type": str(b.get("type") or ""), "size": str(b.get("size") or ""),
            "seconds": b.get("seconds"),
            "materials": [{k: m[k] for k in ("name", "scu", "qty") if k in m}
                          for m in b.get("materials") or [] if isinstance(m, dict) and m.get("name")],
        }
    BLUEPRINTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = BLUEPRINTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": version, "blueprints": keep}), encoding="utf-8")
    tmp.replace(BLUEPRINTS_FILE)
    _blueprints = keep


def forget_cache() -> None:
    """The overlay reads the file fresh after the launcher refreshed it."""
    global _blueprints
    _blueprints = None


# -- what a plan shows (the website's craftPlans.ts planView, in Python) ---------------------
def view(plan: Plan, bps: dict[str, dict] | None = None) -> dict:
    """{lines: [{item, name, needs: [{name, scu, qty, gathered, have}]}], mine: [{name, scu, raw,
    ticked}], gather: [{name, qty, ticked}], refine: [{name, scu, have}], progress: {mine, refine,
    craft} (percent)}."""
    bps = blueprints() if bps is None else bps
    lines = []
    for item in plan.items:
        bp = bps.get(item["blueprint"]) or {}
        needs = []
        for i, m in enumerate(bp.get("materials") or []):
            gathered = "scu" not in m
            needs.append({"name": m["name"], "scu": (m.get("scu") or 0) * item["qty"],
                          "qty": (m.get("qty") or 0) * item["qty"], "gathered": gathered,
                          "have": bool(item["mats"][i]) if i < len(item["mats"]) else False})
        lines.append({"item": item, "name": bp.get("name") or "Not in the current game", "blueprint": bp,
                      "needs": needs})
    totals: dict[str, dict] = {}
    for line in lines:
        for n in line["needs"]:
            t = totals.setdefault(n["name"], {"name": n["name"], "scu": 0.0, "qty": 0, "gathered": n["gathered"],
                                              "have": 0.0})
            t["scu"] += n["scu"]
            t["qty"] += n["qty"]
            if n["have"]:
                t["have"] += n["qty"] if n["gathered"] else n["scu"]
    ordered = sorted(totals.values(), key=lambda t: (-t["scu"], -t["qty"], t["name"]))
    ticked = set(plan.ores)
    mine = [{**t, "raw": t["scu"] / (plan.yield_pct / 100), "ticked": t["name"] in ticked}
            for t in ordered if not t["gathered"]]
    gather = [{**t, "ticked": t["name"] in ticked} for t in ordered if t["gathered"]]
    refine = [{"name": t["name"], "scu": t["scu"], "have": t["have"]} for t in mine]
    need_n = sum(len(line["needs"]) for line in lines)
    have_n = sum(1 for line in lines for n in line["needs"] if n["have"])
    qty = sum(i["qty"] for i in plan.items)
    done = sum(i["done"] for i in plan.items)

    def pct(a, b):
        return round(a / b * 100) if b else 0
    return {"lines": lines, "mine": mine, "gather": gather, "refine": refine,
            "progress": {"mine": pct(sum(m["ticked"] for m in mine) + sum(g["ticked"] for g in gather),
                                     len(mine) + len(gather)),
                         "refine": pct(have_n, need_n), "craft": pct(done, qty)}}


def scu(n: float) -> str:
    return f"{round(n):,} SCU" if n >= 10 else f"{round(n, 2):g} SCU"
