"""Star Citizen's local game telemetry feed (5.0+): live game state from the game itself.

From 5.0 the game client can serve `sc.game.telemetry.v1.GameTelemetryService` over gRPC on this
PC: an official, opt-in interface for external apps (switched on in the channel's user.cfg; see
`enable_in_user_cfg`, or in game under Options > Comms, FOIP, VR & Head Tracking). Nothing is read
from the game's memory and nothing is injected. Docs: developers.robertsspaceindustries.com/sc/sdk.

Every call sends the player's passphrase (`authorization: Bearer <passphrase>`, cvar
server.game.telemetry.passphrase; the setting `telemetry_passphrase`, which we also write into our
user.cfg block so the game and the app agree).

CIG's developer terms: telemetry stays on this PC. Nothing from the feed is synced online (app.sync
sends only what Game.log says; app.money keeps the balance history locally).
`TelemetryStream` sends a frame ~20 times a second: game state, the player (aUEC balance,
CrimeStat, location, jurisdiction, armistice, tracked contract, vitals), the vehicle (name, quantum
travel), events (spawn, death, downed, seat changes) and, with `debug.displayinfo`, performance
(FPS, frame/GPU times, VRAM, ping, packet loss, server FPS, shard).

- Schema: the protobuf descriptors are compiled into StarCitizen.exe; `load_schema` reads them
  from the installed exe (cached per exe), so a patch that adds fields needs no app release.
  assets/telemetry.pb (from PTU 5.0.202) is the fallback.
- `Snapshot.from_dict` turns a frame (as a dict) into the few things the app uses; `diff` turns two
  snapshots into the same `app.gamelog.Event` kinds the log reader makes (plus `balance` and
  `crimestat`), so `app.tracker.SessionTracker` takes either.
- `TelemetryReader` connects, reconnects and emits snapshots and events on the GUI thread.

The feed has no history and no contract accepted/completed, payouts, blueprints, shops or
refinery: those stay with Game.log (`FEED_KINDS` are the log kinds the feed replaces while it's
connected).
"""

from __future__ import annotations

import mmap
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, Signal

from app import config, osutil
from app.gamelog import Event

PACKAGE = "sc.game.telemetry.v1"
SERVICE = f"/{PACKAGE}.GameTelemetryService"
_PROTO_PREFIX = b"sc/game/telemetry/v1/"
CACHE = config.CACHE_DIR / "telemetry"
DEFAULT_PORT = 2942        # the game's default (grpc.client.server.port); LIVE 4.10 ignores the setting
RETRY_SECONDS = 5.0
STALE_SECONDS = 5.0       # no new frame (sequence) for this long: the feed counts as gone
LOCKOUT_SECONDS = 1.5     # RESOURCE_EXHAUSTED: the game refuses everyone for up to a second
PASSPHRASE_MAX = 128
PASSPHRASE_KEY = "server.game.telemetry.passphrase"
PORT_KEY = "grpc.client.server.port"

# Log event kinds the feed replaces while it's connected (live only: history stays the log's).
# Not the ship: the game sends the vehicle only while you're seated in it (live test 2026-12-26:
# spawned in a Galaxy's bed, on foot, no vehicle sub-frame), so the log's boarding stays.
FEED_KINDS = frozenset({"spawned", "death", "incapacitated", "location", "jurisdiction",
                        "armistice_enter", "armistice_leave", "qt_target", "qt_arrived"})

# user.cfg lines that switch the feed on. Our block is marked so it can be found and removed.
CFG_BEGIN = "-- SC-Toolbox: game data feed (begin)"
CFG_END = "-- SC-Toolbox: game data feed (end)"
CFG_SETTINGS = {
    "grpc.client.server.enabled": "1",                 # host the local services server…
    "server.game.telemetry.enabled": "1",              # …with the telemetry service on it
    "server.game.telemetry.debug.displayinfo": "1",    # FPS, ping, server FPS… for the monitor
}


def valid_passphrase(text: str) -> bool:
    """What the game accepts: 1-128 printable ASCII characters, no space (or dash) at either end."""
    return (0 < len(text) <= PASSPHRASE_MAX and all(32 <= ord(c) < 127 for c in text)
            and text == text.strip(" -"))


def generate_passphrase() -> str:
    """A random passphrase: 32 letters and digits (no characters a user.cfg could trip over)."""
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(32))


_REGIONS = {"euw": "EU West", "eue": "EU East", "eu": "EU", "use": "US East", "usw": "US West",
            "us": "US", "apse": "Asia SE", "apne": "Asia NE", "aps": "Asia S", "ap": "Asia", "sa": "S America",
            "au": "Australia"}
_SHARD_RE = re.compile(r"^pub_([a-z]+?)(\d+[a-z]?)_(\d+)_(\d+)$")


def shard_label(shard_id: str) -> str:
    """"pub_euw1b_13459838_140" → "EU West 1b · instance 140" (the game sends no shard name: an id
    of region and zone, the build, and the instance number). Unknown shapes come back as they are."""
    m = _SHARD_RE.match(shard_id or "")
    if not m:
        return shard_id or ""
    region, zone, _build, instance = m.groups()
    return f"{_REGIONS.get(region, region.upper())} {zone} · instance {instance}"


def _bundled_schema() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "telemetry.pb"


# -- schema ------------------------------------------------------------------------------------

def _varint(data, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


# FileDescriptorProto's fields: number → wire type (2 = length-delimited, 0 = varint).
_FILE_FIELDS = {1: 2, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 9: 2, 10: 0, 11: 0, 12: 2, 14: 0}


def _descriptor_end(data, start: int, limit: int) -> int:
    """Where the serialized FileDescriptorProto starting at `start` ends: the first byte that
    isn't one of its fields (the exe keeps it as a plain byte string)."""
    pos = start
    while pos < limit:
        try:
            tag, after = _varint(data, pos)
        except (ValueError, IndexError):
            break
        number, wire = tag >> 3, tag & 7
        if _FILE_FIELDS.get(number) != wire:
            break
        if wire == 0:
            _value, after = _varint(data, after)
        else:
            length, after = _varint(data, after)
            after += length
        if after > limit:
            break
        pos = after
    return pos


def scan_descriptors(data) -> dict[str, bytes]:
    """The telemetry .proto files' serialized descriptors found in `data` (the exe's bytes),
    by file name."""
    from google.protobuf import descriptor_pb2

    found: dict[str, bytes] = {}
    for m in re.finditer(re.escape(b"\x0a") + b"[\x01-\x7f]" + re.escape(_PROTO_PREFIX), data):
        start = m.start()
        end = _descriptor_end(data, start, min(len(data), start + 1_000_000))
        blob = bytes(data[start:end])
        fdp = descriptor_pb2.FileDescriptorProto()
        try:
            fdp.ParseFromString(blob)
        except Exception:
            continue
        if fdp.name.startswith(_PROTO_PREFIX.decode()) and fdp.package == PACKAGE and (
                fdp.message_type or fdp.service or fdp.enum_type):
            # Keep the most complete copy when a name shows up more than once.
            if len(blob) > len(found.get(fdp.name, b"")):
                found[fdp.name] = blob
    return found


def schema_from_exe(exe: Path) -> bytes | None:
    """A FileDescriptorSet (serialized) of the telemetry schema in this exe, or None (pre-5.0)."""
    from google.protobuf import descriptor_pb2

    with open(exe, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        files = scan_descriptors(data)
    if not any(name.endswith("/api.proto") for name in files):
        return None
    fds = descriptor_pb2.FileDescriptorSet()
    for blob in files.values():
        fds.file.add().ParseFromString(blob)
    return fds.SerializeToString()


def cached_schema(exe: Path | None) -> bytes | None:
    """The installed game's schema, read once per exe build and kept in the cache folder."""
    if exe is None or not exe.is_file():
        return None
    st = exe.stat()
    path = CACHE / f"schema-{st.st_size}-{int(st.st_mtime)}.pb"
    if path.is_file():
        data = path.read_bytes()
        return data or None              # empty: this exe has no telemetry
    data = schema_from_exe(exe)
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data or b"")
    except OSError:
        pass
    return data


class Schema:
    """The message classes, by short name (TelemetryStreamResponse, …)."""

    def __init__(self, fds_bytes: bytes):
        from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

        fds = descriptor_pb2.FileDescriptorSet()
        fds.ParseFromString(fds_bytes)
        names = {f.name for f in fds.file}
        ordered, pending = [], list(fds.file)
        while pending:                   # dependencies first
            ready = [f for f in pending if all(d in {o.name for o in ordered} or d not in names
                                               for d in f.dependency)]
            if not ready:
                raise ValueError("telemetry schema has a dependency loop")
            ordered += ready
            pending = [f for f in pending if f not in ready]
        pool = descriptor_pool.DescriptorPool()
        classes = message_factory.GetMessages(ordered, pool=pool)
        self.messages = {name.rsplit(".", 1)[-1]: cls for name, cls in classes.items()}

    def __getitem__(self, name: str):
        return self.messages[name]


def load_schema(exe: Path | None = None) -> Schema:
    data = None
    try:
        data = cached_schema(exe)
    except Exception as exc:              # a strange exe must not stop the app
        print(f"telemetry: reading the schema from {exe} failed: {exc}")
    return Schema(data or _bundled_schema().read_bytes())


# -- frames ------------------------------------------------------------------------------------

def _enum(value, prefix: str) -> str:
    """"GAME_STATE_IN_GAME" → "in_game"."""
    text = str(value or "")
    return text[len(prefix):].lower() if text.startswith(prefix) else text.lower()


def _gauge(g) -> float | None:
    if not isinstance(g, dict) or not g.get("max"):
        return None
    return float(g.get("current") or 0) / float(g["max"])


@dataclass
class Snapshot:
    """What the app uses from one telemetry frame."""
    time: datetime
    sequence: int = 0
    game_state: str = ""                 # front_end | loading | in_game
    menu_open: bool = False
    player: str = ""
    balance: int | None = None           # aUEC
    crimestat: int | None = None
    locomotion: str = ""                 # on_foot | eva | seated
    seat: str = ""
    operator_mode: str = ""              # flight, combat, mining, salvage, quantum_navigation…
    location: list[str] = field(default_factory=list)   # display names, as the game lists them
    jurisdiction: str = ""
    armistice: bool | None = None
    vehicle: str = ""                    # the ship you're in (its display name)
    vehicle_class: str = ""
    qt_state: str = ""                   # off | idle | aligning | traveling | cooldown
    qt_destination: str = ""
    qt_eta: float | None = None          # seconds
    qt_distance: float | None = None     # metres
    contract: dict | None = None         # tracked: id, title, giver, objective, done, total, ends_at
    contract_revision: int | None = None # None: no tracked contract
    vitals: dict = field(default_factory=dict)          # health, oxygen, hunger, thirst: 0..1
    perf: dict | None = None             # fps, frame_ms, gpu_ms, vram_mb, vram_budget_mb, ping_ms…
    events: list[str] = field(default_factory=list)     # spawn, dead, downed, respawn, enter/leave_seat

    @property
    def in_game(self) -> bool:
        return self.game_state == "in_game"

    @property
    def place(self) -> str:
        """The most specific location name. Which end of the hierarchy that is gets checked
        against a real frame (first live test); assumed root → leaf."""
        return self.location[-1] if self.location else ""

    @classmethod
    def from_dict(cls, d: dict, now: datetime | None = None) -> "Snapshot":
        header = d.get("header") or {}
        ms = int(header.get("game_time_unix_ms") or 0)
        when = datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else (now or datetime.now(timezone.utc))
        snap = cls(time=when, sequence=int(header.get("sequence") or 0))
        game = d.get("game") or {}
        snap.game_state = _enum(game.get("state"), "GAME_STATE_")
        snap.menu_open = bool(game.get("menu_open"))
        debug = game.get("debug")
        if isinstance(debug, dict):
            net, server, vram = debug.get("network") or {}, debug.get("server") or {}, debug.get("vram") or {}
            snap.perf = {
                "fps": debug.get("fps"), "frame_ms": debug.get("frame_time_ms"),
                "main_ms": debug.get("main_thread_ms"), "render_ms": debug.get("render_thread_ms"),
                "gpu_ms": debug.get("gpu_ms"),
                "vram_mb": vram.get("used_mb"), "vram_budget_mb": vram.get("budget_mb"),
                "ping_ms": net.get("ping_ms"), "packet_loss": net.get("packet_loss_percent"),
                "net_in_bps": net.get("bits_per_second_in"), "net_out_bps": net.get("bits_per_second_out"),
                "server_fps": server.get("fps"), "server_hitches": server.get("hitch_count"),
                "server_min_ms": server.get("min_frame_time_ms"),
                "server_max_ms": server.get("max_frame_time_ms"),
                "shard": debug.get("shard_name") or debug.get("shard_id") or "",
            }
        actor = d.get("actor") or {}
        state = actor.get("state")
        if isinstance(state, dict):
            snap.player = state.get("player_name") or ""
            snap.balance = int(state.get("uec_balance") or 0)
            snap.crimestat = int(state.get("crime_stat") or 0)
            snap.locomotion = _enum(state.get("locomotion"), "ACTOR_LOCOMOTION_STATE_")
            snap.seat = state.get("seat_name") or ""
            snap.operator_mode = _enum(state.get("operator_mode"), "ACTOR_OPERATOR_MODE_")
            loc = state.get("location") or {}
            snap.location = [n.get("display_name") or n.get("id") or "" for n in loc.get("hierarchy") or []]
            snap.jurisdiction = ((loc.get("jurisdiction") or {}).get("display_name") or "") if loc else ""
            snap.armistice = bool(loc.get("armistice_zone")) if loc else None
            tracked = state.get("tracked_contract")
            if isinstance(tracked, dict):
                snap.contract_revision = int(tracked.get("revision") or 0)
            details = (tracked or {}).get("details")
            if isinstance(details, dict):
                ends = details.get("ends_at_unix_ms")
                snap.contract = {
                    "id": details.get("contract_id") or "", "title": details.get("title") or "",
                    "giver": details.get("giver_name") or "",
                    "objective": (details.get("current_objective") or {}).get("text") or "",
                    "done": int(details.get("objectives_completed") or 0),
                    "total": int(details.get("objectives_total") or 0),
                    "ends_at": datetime.fromtimestamp(int(ends) / 1000, timezone.utc) if ends else None,
                }
        vitals = actor.get("vitals") or {}
        for key in ("health", "oxygen", "hunger", "thirst"):
            value = _gauge(vitals.get(key))
            if value is not None:
                snap.vitals[key] = value
        vehicle = ((d.get("vehicle") or {}).get("state")) or {}
        if vehicle:
            snap.vehicle = vehicle.get("name") or ""
            snap.vehicle_class = vehicle.get("class_name") or ""
            qt = vehicle.get("quantum_travel") or {}
            if qt:
                snap.qt_state = _enum(qt.get("state"), "QUANTUM_TRAVEL_STATE_")
                snap.qt_destination = (qt.get("destination") or {}).get("display_name") or ""
                snap.qt_eta = qt.get("eta_seconds")
                snap.qt_distance = qt.get("remaining_distance_m")
        snap.events = [_enum(e.get("type"), "GAME_EVENT_TYPE_ACTOR_")
                       for e in (d.get("events") or {}).get("events") or [] if isinstance(e, dict)]
        return snap


def diff(prev: Snapshot | None, cur: Snapshot, session: str = "", channel: str = "") -> list[Event]:
    """What changed between two frames, as app.gamelog events (the log's kinds and data keys,
    so the session tracker handles them alike) plus `balance` and `crimestat`."""
    out: list[Event] = []

    def emit(kind: str, **data) -> None:
        out.append(Event(kind, cur.time, {**data, "source": "feed"}, session, channel=channel))

    for e in cur.events:
        kind = {"spawn": "spawned", "respawn": "spawned", "dead": "death", "downed": "incapacitated"}.get(e)
        if kind:
            emit(kind)
    if not cur.in_game:
        return out
    was = prev if prev is not None and prev.in_game else None
    if cur.place and (was is None or cur.place != was.place):
        emit("location", location=cur.place, path=list(cur.location))
    if cur.jurisdiction and (was is None or cur.jurisdiction != was.jurisdiction):
        emit("jurisdiction", jurisdiction=cur.jurisdiction)
    if cur.armistice is not None and was is not None and was.armistice is not None \
            and cur.armistice != was.armistice:
        emit("armistice_enter" if cur.armistice else "armistice_leave")
    if cur.vehicle != (was.vehicle if was else ""):
        if was is not None and was.vehicle:
            emit("ship_left", ship=was.vehicle)
        if cur.vehicle:
            emit("ship_boarded", ship=cur.vehicle, ship_class=cur.vehicle_class)
    if cur.qt_destination and (was is None or cur.qt_destination != was.qt_destination):
        emit("qt_target", target=cur.qt_destination)
    if was is not None and was.qt_state == "traveling" and cur.qt_state not in ("traveling", ""):
        emit("qt_arrived", target=was.qt_destination)
    if cur.balance is not None and (was is None or cur.balance != was.balance):
        emit("balance", balance=cur.balance,
             delta=None if was is None or was.balance is None else cur.balance - was.balance)
    if cur.crimestat is not None and (was is None or cur.crimestat != was.crimestat):
        emit("crimestat", level=cur.crimestat)
    return out


# -- user.cfg ----------------------------------------------------------------------------------

def user_cfg_enabled(channel_root: Path) -> bool:
    try:
        text = (channel_root / "user.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return bool(re.search(r"^\s*server\.game\.telemetry\.enabled\s*=\s*1\s*$", text, re.M))


def _without_block(text: str) -> str:
    return re.sub(rf"\n?{re.escape(CFG_BEGIN)}.*?{re.escape(CFG_END)}\n?", "\n", text, flags=re.S)


def _cfg_value(text: str, key: str) -> str | None:
    """The last `key = value` in user.cfg text (the game applies them in order)."""
    found = re.findall(rf"^\s*{re.escape(key)}\s*=?[ \t]*(.*?)\s*$", text, re.M | re.I)
    return found[-1] if found else None


def _read_cfg(channel_root: Path) -> str:
    try:
        return (channel_root / "user.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def own_passphrase(channel_roots) -> str:
    """A passphrase the player set in a user.cfg themselves (outside our block), or ""."""
    for root in channel_roots:
        value = _cfg_value(_without_block(_read_cfg(root)), PASSPHRASE_KEY)
        if value and valid_passphrase(value):
            return value
    return ""


def cfg_port(channel_root: Path | None) -> int | None:
    """grpc.client.server.port from the channel's user.cfg, if set (1024-65535)."""
    if channel_root is None:
        return None
    value = _cfg_value(_read_cfg(channel_root), PORT_KEY)
    try:
        port = int(value) if value else 0
    except ValueError:
        return None
    return port if 1024 <= port <= 65535 else None


def enable_in_user_cfg(channel_root: Path, on: bool = True, passphrase: str = "") -> None:
    """Adds (or removes) our marked block in the channel's user.cfg, keeping every other line.
    Settings already set outside our block are left alone and not repeated (a passphrase the
    player wrote there wins). The game reads user.cfg when it starts, so it takes effect on the
    next launch."""
    path = channel_root / "user.cfg"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        text = ""
    text = _without_block(text).strip("\n")
    if on:
        own = {m.group(1).lower() for m in re.finditer(r"^\s*([\w.]+)\s*=", text, re.M)}
        wanted = dict(CFG_SETTINGS)
        if passphrase and valid_passphrase(passphrase):
            wanted[PASSPHRASE_KEY] = passphrase
        lines = [f"{k} = {v}" for k, v in wanted.items() if k.lower() not in own]
        if lines:
            text = "\n".join(filter(None, [text, CFG_BEGIN, *lines, CFG_END]))
    path.write_text(text + "\n" if text else "", encoding="utf-8")


# -- reader ------------------------------------------------------------------------------------

def game_process() -> psutil.Process | None:
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (proc.info["name"] or "").lower()
            argv0 = ((proc.info["cmdline"] or [""])[0] or "").lower().replace("\\", "/")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        exe = osutil.GAME_EXE
        if name == exe or argv0 == exe or argv0.endswith("/" + exe):
            return proc
    return None


def exe_of(proc: psutil.Process) -> Path | None:
    """The running StarCitizen.exe's path (under Wine its command line has the Windows path,
    Z:\\ being the Linux root)."""
    try:
        argv0 = (proc.cmdline() or [""])[0]
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    if sys.platform != "win32" and re.match(r"^[A-Za-z]:\\", argv0):
        if argv0[0].upper() != "Z":
            return None                  # another Wine drive: no way to know where it points
        argv0 = argv0[2:].replace("\\", "/")
    path = Path(argv0)
    return path if path.is_file() else None


_RUNNING_RE = re.compile(rb"Local services server is running on [\d.]+:(\d+)")


def logged_port(exe: Path | None) -> int | None:
    """The port the game says its local services server runs on (Game.log, next to Bin64)."""
    if exe is None:
        return None
    try:
        with open(exe.parent.parent / "Game.log", "rb") as f:
            found = _RUNNING_RE.findall(f.read())
    except OSError:
        return None
    return int(found[-1]) if found else None


def listening_ports(proc: psutil.Process) -> list[int]:
    """The local TCP ports the game listens on (the telemetry server is one of them). Under Wine
    a socket can belong to wineserver instead, so callers also try the logged and default ports."""
    try:
        conns = proc.net_connections(kind="tcp")
    except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
        return []
    return sorted({c.laddr.port for c in conns if c.status == psutil.CONN_LISTEN and c.laddr})


def session_of(exe: Path | None) -> str:
    """The Game.log session id of the running game (the log next to Bin64), or ""."""
    if exe is None:
        return ""
    from app import gamelog

    path = exe.parent.parent / gamelog.LOG_NAME
    return gamelog._read_head(path)[0] if path.is_file() else ""


class TelemetryReader(QObject):
    """Follows the running game's telemetry feed. States: "off", "waiting" (no game running),
    "no_passphrase" (none set: the app asks), "connecting", "rejected" (the game refused the
    passphrase: wrong, or regenerated in game; retried only once it changes), "unavailable" (the
    game runs but serves no feed: not switched on, or before 5.0), "connected". Signals are queued
    onto the GUI thread. `passphrase_fn` gives the passphrase to send (read on each connect)."""

    state_changed = Signal(str)
    snapshot = Signal(object)            # Snapshot, every frame
    event = Signal(object)               # app.gamelog.Event, on changes

    def __init__(self, parent=None, passphrase_fn=None):
        super().__init__(parent)
        self._passphrase_fn = passphrase_fn or (lambda: "")
        self._rejected: str | None = None    # the passphrase the game refused
        self._state = "off"
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._call = None
        self.last: Snapshot | None = None
        self.last_frame_at = 0.0             # when the frame sequence last moved on
        self._contract: tuple[int, dict] | None = None   # (revision, details): sent once per revision
        self.port: int | None = None
        self.session = ""
        self.channel = ""

    @property
    def state(self) -> str:
        return self._state

    @property
    def live(self) -> bool:
        """New frames are arriving now (a repeated sequence is a resent frame: a frozen stream
        isn't live)."""
        return self._state == "connected" and time.monotonic() - self.last_frame_at < STALE_SECONDS

    def retry(self) -> None:
        """The passphrase changed: try again now."""
        self._rejected = None
        self._wake.set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="telemetry", daemon=True)
        self._thread.start()

    def _sleep(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        call = self._call
        if call is not None:
            call.cancel()
        self._set_state("off")

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.state_changed.emit(state)

    def _run(self) -> None:
        import grpc

        schema: Schema | None = None
        while not self._stop.is_set():
            proc = game_process()
            if proc is None:
                self.last, schema, self._contract, self.session = None, None, None, ""
                self._set_state("waiting")
                self._sleep(RETRY_SECONDS)
                continue
            passphrase = self._passphrase_fn() or ""
            if not passphrase:
                self._set_state("no_passphrase")
                self._sleep(RETRY_SECONDS)
                continue
            if passphrase == self._rejected:
                self._set_state("rejected")      # don't hammer the game with a wrong one
                self._sleep(RETRY_SECONDS)
                continue
            exe = exe_of(proc)
            if schema is None:
                schema = load_schema(exe)
                # …/<channel>/Bin64/StarCitizen.exe
                self.channel = exe.parent.parent.name.upper() if exe else ""
            self.session = session_of(exe) or self.session
            self._set_state("connecting")
            ports = list(dict.fromkeys(p for p in (
                self.port, cfg_port(exe.parent.parent if exe else None), logged_port(exe),
                DEFAULT_PORT, *listening_ports(proc)) if p))
            outcome = "none"
            for port in ports:
                if self._stop.is_set():
                    return
                outcome = self._stream(grpc, schema, port, passphrase)
                if outcome in ("frames", "rejected", "locked"):
                    self.port = port
                    break
            if outcome == "rejected":
                self._rejected = passphrase
                self._set_state("rejected")
                continue
            if outcome == "locked":
                self._sleep(LOCKOUT_SECONDS)
                continue
            if outcome == "none":
                self.port = None
                self._set_state("unavailable")
            self._sleep(RETRY_SECONDS)

    def _stream(self, grpc, schema: Schema, port: int, passphrase: str) -> str:
        """Reads frames from one port until the stream ends. Returns "frames" (it gave some),
        "rejected" (wrong passphrase), "locked" (lockout after wrong ones) or "none"."""
        from google.protobuf import json_format

        got = False
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            method = channel.unary_stream(
                f"{SERVICE}/TelemetryStream", request_serializer=lambda m: m.SerializeToString(),
                response_deserializer=schema["TelemetryStreamResponse"].FromString)
            try:
                self._call = method(schema["TelemetryStreamRequest"](), wait_for_ready=False,
                                    metadata=(("authorization", f"Bearer {passphrase}"),))
                for frame in self._call:
                    if self._stop.is_set():
                        break
                    snap = self._carry_contract(Snapshot.from_dict(json_format.MessageToDict(
                        frame, preserving_proto_field_name=True)))
                    if not got:
                        got = True
                        self._set_state("connected")
                    prev = self.last
                    if prev is None or snap.sequence != prev.sequence:
                        self.last_frame_at = time.monotonic()
                    for e in diff(prev, snap, self.session, self.channel):
                        self.event.emit(e)
                    self.last = snap
                    self.snapshot.emit(snap)
            except grpc.RpcError as exc:
                code = exc.code() if hasattr(exc, "code") else None
                if code == grpc.StatusCode.UNAUTHENTICATED:
                    return "rejected"
                if code == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    return "frames" if got else "locked"
            finally:
                self._call = None
        return "frames" if got else "none"

    def _carry_contract(self, snap: Snapshot) -> Snapshot:
        """The tracked contract's details come once per revision: keep the last ones."""
        if snap.contract_revision is None:
            self._contract = None
        elif snap.contract is not None:
            self._contract = (snap.contract_revision, snap.contract)
        elif self._contract is not None and self._contract[0] == snap.contract_revision:
            snap.contract = self._contract[1]
        return snap
