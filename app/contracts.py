"""Mission database: every contract in the game data, summarised into one
structured, cached record per contract, to add details to the missions seen
in Game.log (and to browse).

Per contract (keys of each record):
- identity: id, debug, generator, handler (the sub-generator), template
- display: title, description, type (mobiGlas mission type), contractor,
  faction, illegal
- availability: systems, locations (the game's own locality names),
  star_systems and places ("Rustville (Pyro I)": planets or places it's
  limited to, when narrower than a system), rank (minimum standing,
  localized), rank_index (its step on the contractor's ladder, 0 = the
  first) and rank_ladder, max_rank, crimestat range, needs_completed
  (earlier completions required) and needs ([{id, count}]: the contracts
  that count for it), max_players, can_share, once_only
- rewards: rep, blueprints [{chance, items}], items [{name, class, amount,
  vehicle}] (scrip, Battaglia's and Wikelo's items and ships), payout (fixed amounts only), calculated_payout, partial_payout,
  partial_bands ([{min, max, multiplier}]: done min–max % pays multiplier ×
  the reward), buy_in (aUEC you pay to take it); rules (re-accepting and
  cooldowns, minutes); enemies [{stage, kind, name, count, target}];
  legacy (an older, MissionBrokerEntry based contract: fixed pay, mostly
  Covalex hauling)
- reputation (5.0 guilds): requirements [{who, guild, rank, max_rank, index,
  ladder}] lists every standing the contract asks for: the contractor's own
  rank (the same as rank above) and, for the 5.0 career boards, the rank in
  its guild (Industrial, Mercenary, Transport…), both needed. guild names the
  contract's guild ("" for none). rep is the contractor's own rep, guild_rep
  the rep with its guild, rep_rewards [{who, guild, amount}] lists both;
  rep_calculated: the game works the rep out when offered (no amount in the files).
- combat: "ship" and/or "fps" when the mission spawns hostile ships /
  hostile people on foot (see `_Extractor.combat`)
- work: stages [{name, kind, starts_active}] and flow (the template's
  mission steps), cargo [{resource, min_scu, max_scu}], hand_in (items to
  bring: [[{name, class, amount, or_more, vehicle}, …], …], each line a list
  of alternatives; Wikelo's recipes, gathering jobs), salvage_percent,
  est_minutes, deadline_minutes, difficulty and difficulty_detail

The aUEC reward of "calculated" contracts (nearly all) isn't in the game
data: the server works it out when the mission is offered, from the contract's
time to complete and difficulty. `payout_estimate` reproduces it (see
estimate_payout): 93 % exact on 4.10.3, the rest one 250 step off.

The log's marker lines carry `contractDefinitionId` (a contract's `id`) and
the debug name. Instanced contracts log the debug name with a `_<n>` suffix
and an id that isn't in the data; they're matched by name instead.

Also the category of every crafting blueprint (`blueprint_category`), keyed
by the item name the log shows, and `guilds`: {guild: [factions whose
contracts need or pay its rep]} (5.0+).

Names are the game's own (the packed global.ini); an installed localization such
as StarStrings only fills keys the packed one lacks, and gives the blueprint
aliases the log may show. Built once per game build (Game2.dcb) by
app.datahub, which caches it; read it with datahub.read_game("contracts", …).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app import config
from app.datacore import DataCore

CACHE = config.CACHE_DIR / "contracts"
FORMAT = 12  # bump when the extracted shape changes
# A localization installed next to the game (e.g. StarStrings): the log shows its names ("Received
# Blueprint: …"), so they are aliases for matching; what we show is the game's own (packed) text.
INSTALLED_INI = ("Data", "Localization", "english", "global.ini")

_MARKUP_RE = re.compile(r"<[^>]+>")
_PLANET_RE = re.compile(r"^@StarMapObject\.(Stanton|Pyro|Nyx)\d+[a-z]?$")


def _guid(hex32: str) -> str:
    """DataCore GUID value (hex of the stored bytes) → the text form the log uses."""
    b = bytes.fromhex(hex32)
    h = b[0:8][::-1].hex() + b[8:16][::-1].hex()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _loc(table: dict[str, str], key, fallback: str = "") -> str:
    if isinstance(key, str) and key.startswith("@"):
        text = table.get(key[1:].lower())
        if text:
            return text
    return fallback


def _clean(text: str) -> str:
    """Localized text → plain text (markup tags and ~mission(...) tokens out)."""
    text = _MARKUP_RE.sub("", text.replace("\\n", "\n"))
    # The placeholder's name ("[Location]", "[Target Name]") instead of "…".
    text = re.sub(r"~mission\(([^)|]*)[^)]*\)", lambda m: f"[{_token(m.group(1))}]", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _title(text: str) -> str:
    """Without the reward markers StarStrings adds ("… [200 Rep] [BP]*"),
    which the overlay shows as chips anyway."""
    text = _clean(text)
    return re.sub(r"\s*\[(?:[\d,]+ Rep|BP)\]\*?", "", text).strip()


def _token(name: str) -> str:
    """'TargetName' / 'location' / 'Item1' → 'Target Name' / 'Location' / 'Item 1'."""
    words = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.strip()))
    return words[:1].upper() + words[1:] if words else "…"


def _enemy_label(raw: str) -> str:
    """a spawn group's or property's dev name in words: "Techi x 1 - SC C" → "Techie",
    "BP_SpawnDescription_EliminateAll" → "Eliminate All", "Wave1" → "Wave 1"."""
    text = re.sub(r"\s*x\s*\d+.*$|\s+-\s+.*$", "", raw)
    text = re.sub(r"(?i)(?:npc)?spawn_?descriptions?|(?<![a-z])bp(?![a-z])|_bp$|^bp_", " ", text)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)|_", " ", text)
    text = re.sub(r"\bTechi\b", "Techie", re.sub(r"(?i)\bship$", "", re.sub(r"\s+", " ", text).strip())).strip()
    text = re.sub(r"\b0(\d)\b", r"\1", text)
    return text[:1].upper() + text[1:]


def _find_all(obj, type_name: str, out: list | None = None) -> list:
    out = [] if out is None else out
    if isinstance(obj, dict):
        if obj.get("_type") == type_name:
            out.append(obj)
        for v in obj.values():
            _find_all(v, type_name, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_all(v, type_name, out)
    return out


def _strings(obj) -> list[str]:
    """Every string in a record, at any depth."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def _string_params(obj: dict) -> dict[str, str]:
    params = {}
    for p in _find_all(obj.get("paramOverrides") or {}, "ContractStringParam"):
        params.setdefault(p.get("param"), p.get("value"))
    return params


# Mission localities and star-map objects are named after their records;
# the planets' record names don't say which planet they are.
_PLACES = {
    "Stanton1": "Hurston", "Stanton2": "Crusader", "Stanton3": "ArcCorp", "Stanton4": "microTech",
    "StantonStar": "Stanton", "NyxStar": "Nyx", "PyroStar": "Pyro",
}


def _place(name: str) -> str:
    return _PLACES.get(name, re.sub(r"(?<=[a-z])(?=\d)", " ", name.replace("_", " ")))


def _words(name: str) -> str:
    """'ItemResourceGathering' / 'Easy_PvE_only_action' → 'Item Resource Gathering' / 'Easy PvE only action'."""
    name = name.replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).strip()


class _Extractor:
    def __init__(self, dc: DataCore, loc: dict[str, str], mission_loc: dict[str, str] | None = None):
        self.dc, self.loc = dc, loc
        # Mission titles and descriptions in the game's own words (not an installed community
        # localization such as StarStrings, which rewrites them).
        self.mission_loc = mission_loc or loc
        self._records: dict[str, dict | None] = {}
        self._items: dict[str, str] = {}
        self._templates: dict[str, dict] = {}
        self._tag_names: dict[str, str] = {}
        self._ladders: dict[str, tuple[int, str]] = {}

    def record(self, ref: str | None, depth: int = 3) -> dict | None:
        if not isinstance(ref, str) or not ref.startswith("@"):
            return None
        if ref not in self._records:
            self._records[ref] = self.dc.record(ref[1:], max_depth=depth)
        return self._records[ref]

    def item_name(self, entity_ref: str) -> str:
        """Localized display name of an entity class (what 'Received
        Blueprint: <name>' shows)."""
        if entity_ref not in self._items:
            cls = entity_ref.split(".", 1)[-1]
            self._items[entity_ref] = _loc(self.loc, self.item_loc_key(entity_ref), cls)
        return self._items[entity_ref]

    def item_ref(self, entity_ref: str, amount=1) -> dict:
        """an item as rewards and hand-ins list it: its name, its class (the game's entity class,
        its case kept: a ship's page is cls:<class>) and whether it is a vehicle, to link it to the ship,
        the blueprint or a marketplace."""
        out = {"name": self.item_name(entity_ref), "class": entity_ref.split(".", 1)[-1],
               "amount": int(amount) if isinstance(amount, (int, float)) and amount > 0 else 1}
        if self.is_vehicle(entity_ref):
            out["vehicle"] = True
        return out

    def is_vehicle(self, entity_ref: str) -> bool:
        """A ship or ground vehicle (its entity has VehicleComponentParams)."""
        rec = self.record(entity_ref, depth=2) if entity_ref.startswith("@") else None
        return bool(rec and _find_all(rec, "VehicleComponentParams"))

    def hand_in(self, properties) -> list[list[dict]]:
        """the items a contract asks you to bring (its hauling orders that name item classes:
        Wikelo's recipes, gathering jobs). Each line is a list of alternatives, any one of which does;
        commodities in SCU are `cargo`, and items the mission itself hands you aren't listed."""
        def entry(order: dict) -> dict | None:
            ref = order.get("entityClass")
            if not isinstance(ref, str):
                return None
            least, most = order.get("minAmount") or 1, order.get("maxAmount") or 0
            out = self.item_ref(ref, least)
            out["or_more"] = not most or most > least
            return out

        lines: list[list[dict]] = []
        for orders in _find_all(properties, "MissionPropertyValue_HaulingOrders"):
            for order in orders.get("haulingOrderContent") or []:
                kind = order.get("_type") if isinstance(order, dict) else None
                if kind == "HaulingOrderContent_EntityClass":
                    one = entry(order)
                    if one:
                        lines.append([one])
                elif kind == "HaulingOrderContent_EntityClasses":
                    group = self.record(order.get("haulingEntityClasses"), depth=2) or {}
                    refs = sorted({v for v in _strings(group) if v.startswith("@EntityClassDefinition.")})
                    options = [e for e in (entry({**order, "entityClass": r}) for r in refs) if e]
                    if options:
                        lines.append(options)
                elif kind == "HaulingOrderContent_Or":
                    options = []
                    for option in order.get("options") or []:
                        for sub in _find_all(option, "HaulingOrderContent_EntityClass"):
                            one = entry(sub)
                            if one:
                                options.append(one)
                    if options:
                        lines.append(options)
        # A template's objective names them directly (HaulingOrder_EntityClass, same fields).
        for order in _find_all(properties, "HaulingOrder_EntityClass"):
            one = entry(order)
            if one:
                lines.append([one])
        return lines

    def item_loc_key(self, entity_ref: str) -> str | None:
        """The entity's name key in global.ini ("@item_Name…"), if it has one."""
        rec = self.dc.record(entity_ref[1:], max_depth=4) if entity_ref.startswith("@") else None
        for attach in _find_all(rec, "SAttachableComponentParams") if rec else []:
            key = ((attach.get("AttachDef") or {}).get("Localization") or {}).get("Name")
            return key if isinstance(key, str) else None
        return None

    def blueprint_pool(self, ref: str) -> list[str]:
        pool = self.record(ref, depth=2) or {}
        names = []
        for reward in pool.get("blueprintRewards") or []:
            bp = self.record(reward.get("blueprintRecord"), depth=4) or {}
            entity = ((bp.get("blueprint") or {}).get("processSpecificData") or {}).get("entityClass")
            if entity:
                names.append(self.item_name(entity))
        return sorted(set(names))

    def text(self, key, fallback: str = "") -> str:
        return _clean(_loc(self.loc, key, fallback))

    def template(self, ref: str | None) -> dict:
        """A ContractTemplate, summarised once: type, flags, stages, cargo."""
        if not isinstance(ref, str) or not ref.startswith("@"):
            return {}
        if ref in self._templates:
            return self._templates[ref]
        t = self.dc.record(ref[1:], max_depth=14) or {}
        display = t.get("contractDisplayInfo") or {}
        cls = t.get("contractClass") or {}
        deadline = ((cls.get("autoFinishSettings") or {}).get("contractDeadline") or {})
        stages = []
        for token in t.get("objectiveTokens") or []:
            if isinstance(token, dict) and token.get("debugName"):
                handler = (token.get("objectiveHandler") or {}).get("_type", "") if isinstance(
                    token.get("objectiveHandler"), dict) else ""
                stages.append({"name": _words(token["debugName"]),
                               "kind": _words(handler.removeprefix("ObjectiveHandler_")),
                               "starts_active": bool(token.get("startsActive"))})
        flow = [tr.get("description", "").replace("-&gt;", "→")
                for tr in (t.get("missionFlow") or {}).get("triggers") or []
                if isinstance(tr, dict) and tr.get("description")]
        summary = {
            "name": ref.split(".", 1)[-1],
            "type": self.mission_type(display.get("type")),
            "illegal": bool(display.get("illegal")),
            "can_share": bool(((cls.get("additionalParams") or {}).get("canBeShared"))),
            # In minutes: every hauling template has 300 (a 5 h limit).
            "deadline_minutes": deadline.get("missionCompletionTime")
            if (deadline.get("missionCompletionTime") or 0) > 0 else None,
            "partial_payout": bool(t.get("partialRewardPayout")),
            "partial_bands": self.partial_bands(t.get("partialRewardPayout")),
            "stages": stages,
            "flow": flow,
            "cargo": self.cargo(t.get("contractProperties") or []),
            "spawns": self.spawn_properties(t),   # not saved; contracts override them
        }
        self._templates[ref] = summary
        return summary

    # -- combat ------------------------------------------------------------------
    # The game data has no "combat type". What a mission spawns says it: ship
    # and NPC spawn properties. NPCs on your side carry missionAlliedMarker,
    # and the rest are hostile unless tagged unarmed / not to be killed
    # (civilians, hostages). Ships carry only tags, so a ship group counts as
    # hostile when it's an
    # AI-flown combat group (HumanPilot<skill>) or a mission target/criminal,
    # and isn't marked as civilian, the ship to defend, navy allies, a legal
    # ship, or a prop that ignores hostility (salvage wreck, cargo hulk).
    SPAWN_TYPES = ("MissionPropertyValue_ShipSpawnDescriptions", "MissionPropertyValue_NPCSpawnDescriptions")
    HOSTILE_SHIP_TAGS = {"Target", "Criminal"}
    FRIENDLY_SHIP_TAGS = {"Civilians", "DefendShip", "UEE_Navy", "Legal", "IgnoreHostility"}
    HARMLESS_NPC_TAGS = {"Unarmed", "NoKill"}

    def spawn_properties(self, root) -> dict[str, dict]:
        """Mission property name -> its ship/NPC spawn value."""
        out = {}
        for prop in _find_all(root, "MissionProperty"):
            value = prop.get("value")
            if isinstance(value, dict) and value.get("_type") in self.SPAWN_TYPES:
                out[prop.get("missionVariableName") or str(len(out))] = value
        return out

    def _tags(self, *lists) -> set[str]:
        names = set()
        for tag_list in lists:
            for ref in (tag_list or {}).get("tags") or []:
                if not isinstance(ref, str) or not ref.startswith("@"):
                    continue
                if ref not in self._tag_names:
                    self._tag_names[ref] = (self.dc.record(ref[1:], max_depth=1) or {}).get("tagName") or ""
                names.add(self._tag_names[ref])
        return names

    def combat(self, spawns: dict[str, dict]) -> list[str]:
        kinds = set()
        for value in spawns.values():
            for ship in _find_all(value, "SpawnDescription_Ship"):
                tags = self._tags(ship.get("tags"), ship.get("entityTags"))
                hostile = (any(t.startswith("HumanPilot") for t in tags) or tags & self.HOSTILE_SHIP_TAGS)
                if hostile and not tags & self.FRIENDLY_SHIP_TAGS:
                    kinds.add("ship")
            for npc in _find_all(value, "SpawnDescription_NPCOption"):
                auto = npc.get("autoSpawnSettings") or {}
                if auto.get("missionAlliedMarker"):
                    continue
                tags = self._tags(auto.get("positiveCharacterTags"), npc.get("identifierTags"))
                if not tags & self.HARMLESS_NPC_TAGS:
                    kinds.add("fps")
        return [k for k in ("ship", "fps") if k in kinds]

    def enemies(self, spawns: dict[str, dict]) -> list[dict]:
        """the hostiles each stage spawns: [{stage, kind: "fps" | "ship", name, count}]."""
        out = []
        for var, value in spawns.items():
            stage = _enemy_label(var) if not var.isdigit() else ""
            for group in _find_all(value, "SpawnDescription_NPC_Group"):
                count, hostile = 0, False
                for npc in _find_all(group, "SpawnDescription_NPCOption"):
                    auto = npc.get("autoSpawnSettings") or {}
                    tags = self._tags(auto.get("positiveCharacterTags"), npc.get("identifierTags"))
                    if auto.get("missionAlliedMarker") or tags & self.HARMLESS_NPC_TAGS:
                        continue
                    hostile = True
                    count = max(count, int(auto.get("maxSpawns") or auto.get("maxGroupSize") or 0))
                if hostile:
                    raw = str(group.get("Name") or "")
                    out.append({"stage": stage, "kind": "fps", "name": _enemy_label(raw) or "Hostiles",
                                "count": count or None, "target": "target" in raw.lower()})
            for group in _find_all(value, "SpawnDescription_ShipGroup"):
                count, hostile = 0, False
                for slot in _find_all(group, "SpawnDescription_ShipOptions"):
                    options = [o for o in slot.get("options") or [] if isinstance(o, dict)]
                    if not options:
                        continue
                    tags = self._tags(options[0].get("tags"), options[0].get("entityTags"))
                    if tags & self.FRIENDLY_SHIP_TAGS:
                        continue
                    if any(t.startswith("HumanPilot") for t in tags) or tags & self.HOSTILE_SHIP_TAGS:
                        hostile = True
                        count += int(options[0].get("concurrentAmount") or 1)
                if hostile:
                    raw = str(group.get("Name") or "")
                    out.append({"stage": stage, "kind": "ship", "name": _enemy_label(raw) or "Ships",
                                "count": count or None, "target": "target" in raw.lower()})
        return out

    @staticmethod
    def rules(avail: dict) -> dict:
        """taking it again: after abandoning / failing, and the cooldowns (minutes)."""
        def minutes(key):
            v = avail.get(key)
            return round(float(v), 1) if isinstance(v, (int, float)) and v > 0 else None
        return {"reaccept_abandoned": bool(avail.get("canReacceptAfterAbandoning")),
                "abandon_cooldown": minutes("abandonedCooldownTime"),
                "reaccept_failed": bool(avail.get("canReacceptAfterFailing")),
                "cooldown": minutes("personalCooldownTime") if avail.get("hasPersonalCooldown") else None}

    def org_text(self, text: str, *roots) -> str:
        """"~mission(Contractor|SalvageContractorTitle)" is the text the contractor's
        MissionOrganization keeps under that tag (its string variants); filled in here."""
        if "~mission(" not in text:
            return text
        orgs: dict[str, dict] = {}
        for root in roots:
            for prop in _find_all(root or {}, "MissionProperty"):
                value = prop.get("value") or {}
                if value.get("_type") != "MissionPropertyValue_Organization" or not prop.get("extendedTextToken"):
                    continue
                refs = [o for cond in value.get("matchConditions") or [] for o in (cond.get("organizations") or [])]
                ref = value.get("debugForceChosenOrganization") or (refs[0] if len(refs) == 1 else None)
                if isinstance(ref, str):
                    orgs[prop["extendedTextToken"].lower()] = self.record(ref, depth=2) or {}

        def variant(m: re.Match) -> str:
            org = orgs.get(m.group(1).lower())
            for v in ((org or {}).get("stringVariants") or {}).get("variants") or []:
                tag = v.get("tag")
                if isinstance(tag, str) and tag not in self._tag_names:
                    self._tag_names[tag] = (self.dc.record(tag[1:], max_depth=1) or {}).get("tagName") or ""
                if self._tag_names.get(tag) == m.group(2):
                    return _loc(self.mission_loc, v.get("string"))
            return m.group(0)
        return re.sub(r"~mission\(([^|)]+)\|([^)]+)\)", variant, text)

    def partial_bands(self, rewards) -> list[dict]:
        """PartialContractRewards (inline or a record) → its bands, highest first."""
        if isinstance(rewards, str):
            rewards = self.record(rewards, depth=2)
        bands = [{"min": r.get("minPercentage"), "max": r.get("maxPercentage"),
                  "multiplier": round(float(r.get("currencyRewardMultiplier") or 0), 3)}
                 for r in _find_all(rewards or {}, "PartialContractRewardRange")]
        return sorted(bands, key=lambda b: -(b["min"] or 0))

    def mission_type(self, ref) -> str:
        rec = self.record(ref, depth=0) or {}
        return self.text(rec.get("LocalisedTypeName"), ref.split(".", 1)[-1] if isinstance(ref, str) else "")

    def cargo(self, properties) -> list[dict]:
        out = []
        # (HaulingOrder_Resource: a legacy contract's hauling objective)
        for order in _find_all(properties, "HaulingOrderContent_Resource") + _find_all(properties, "HaulingOrder_Resource"):
            res = self.record(order.get("resource"), depth=0) or {}
            name = self.text(res.get("displayName"), (order.get("resource") or "").split(".", 1)[-1])
            out.append({"resource": name, "min_scu": order.get("minSCU"), "max_scu": order.get("maxSCU")})
        return out

    def standing(self, ref) -> str:
        rec = self.record(ref, depth=0) or {}
        return self.text(rec.get("displayName"), (ref or "").rsplit("_", 1)[-1] if isinstance(ref, str) else "")

    def faction_name(self, ref) -> str:
        return self.text((self.record(ref, depth=1) or {}).get("displayName"))

    @staticmethod
    def is_guild(faction_ref, scope_ref=None) -> bool:
        """5.0's guilds are FactionReputation_Guild_* with their own ladder (ReputationScope_Guild)."""
        return any(isinstance(r, str) and ("_Guild_" in r or r.endswith(".ReputationScope_Guild"))
                   for r in (faction_ref, scope_ref))

    @staticmethod
    def add_rep(info: dict, who: str, guild: bool, amount) -> None:
        """One rep reward: the contractor's own goes to rep, a 5.0 guild's to guild_rep; both listed."""
        if not isinstance(amount, (int, float)) or amount <= 0:
            return
        key = "guild_rep" if guild else "rep"
        info[key] = (info[key] or 0) + int(amount)
        info["rep_rewards"].append({"who": who, "guild": guild, "amount": int(amount)})
        if guild and who:
            info["guild"] = info["guild"] or who

    def requirement(self, faction_ref, scope_ref, min_ref, max_ref) -> dict | None:
        """One standing a contract asks for → {who, guild, rank, max_rank, index, ladder}.
        max_rank is left out when it is a placeholder (the guild ladder's unnamed top steps)."""
        rank = self.standing(min_ref) if min_ref else ""
        if not rank:
            return None
        top = self.standing(max_ref) if max_ref else ""
        guild = self.is_guild(faction_ref, scope_ref)
        who = self.faction_name(faction_ref)
        index, ladder = self.rank_index(min_ref)
        return {"who": who, "guild": guild, "rank": rank,
                "max_rank": "" if "PLACEHOLDER" in top.upper() else top,
                "index": index, "ladder": who if guild and who else ladder}

    def _star_object(self, ref: str) -> tuple[str, str, str]:
        """A StarMapObject → (its star system, the planet/body it is on or is, its own name)."""
        chain = []
        while isinstance(ref, str) and ref.startswith("@StarMapObject.") and len(chain) < 12:
            rec = self.record(ref, depth=0) or {}
            chain.append(self.text(rec.get("name"), ""))
            ref = rec.get("parent")
        if not chain:
            return "", "", ""
        system = chain[-1].removesuffix(" System")
        body = chain[-2] if len(chain) >= 2 else ""
        return system, body, chain[0]

    def locality(self, ref: str) -> tuple[set[str], list[str]]:
        """A MissionLocality → its star systems, and the bodies it covers unless it is whole systems."""
        rec = self.record(ref, depth=1) or {}
        systems, bodies = set(), []
        for loc in rec.get("availableLocations") or []:
            system, _body, own = self._star_object(loc)
            if system:
                systems.add(system)
            # Only planets name the area ("Pyro I", "Monox"); its stations and L-points are too fine.
            if isinstance(loc, str) and _PLANET_RE.match(loc) and own and own not in bodies:
                bodies.append(own)
        name = ref.split(".", 1)[-1]
        whole = name in ("Stanton", "Pyro", "Nyx") or "And" in name or name == "StantonPyroNyx"
        return systems, [] if whole else bodies

    def location(self, ref: str) -> tuple[str, str]:
        """A StarMapObject prerequisite → (its star system, "Place (Body)")."""
        system, body, own = self._star_object(ref)
        if not own or own.removesuffix(" System") == system:
            return system, ""
        return system, own if not body or body in (own, system) else f"{own} ({body})"

    def rank_index(self, ref) -> tuple[int | None, str]:
        """A standing → (its step on its ladder counting from the first non-negative one, the ladder's name)."""
        if not self._ladders:
            for name in self.dc.record_names("SReputationScopeParams."):
                scope = self.dc.record(name, max_depth=1) or {}
                standings = (scope.get("standingMap") or {}).get("standings") or []
                steps = []
                for sref in standings:
                    srec = self.record(sref, depth=0) or {}
                    rep = srec.get("minReputation")
                    if isinstance(rep, (int, float)):
                        steps.append((rep, sref))
                steps.sort()
                ladder = [r for rep, r in steps if rep >= 0]
                label = self.text(scope.get("displayName"), "")
                if not label or label.startswith("@"):
                    label = _words(str(scope.get("scopeName") or "").replace("_", " "))
                for i, sref in enumerate(ladder):
                    self._ladders.setdefault(sref, (i, label))
        if not isinstance(ref, str):
            return None, ""
        return self._ladders.get(ref, (None, ""))

    def availability(self, prerequisites: list) -> dict:
        out: dict = {"systems": [], "locations": [], "rank": "", "rank_ref": None, "crimestat": None,
                     "needs_completed": 0, "needs_tags": [], "star_systems": set(), "places": [], "requirements": []}
        for p in prerequisites:
            if not isinstance(p, dict):
                continue
            t = p.get("_type", "")
            if t == "ContractPrerequisite_Locality" and p.get("localityAvailable"):
                out["systems"].append(_place(p["localityAvailable"].split(".", 1)[-1]))
                systems, places = self.locality(p["localityAvailable"])
                out["star_systems"] |= systems
                out["places"] += places
            elif t == "ContractPrerequisite_Location" and p.get("locationAvailable"):
                out["locations"].append(_place(p["locationAvailable"].split(".", 1)[-1]))
                system, place = self.location(p["locationAvailable"])
                if system:
                    out["star_systems"].add(system)
                if place:
                    out["places"].append(place)
            elif t == "ContractPrerequisite_Reputation" and not p.get("exclude"):
                req = self.requirement(p.get("factionReputation"), p.get("scope"),
                                       p.get("minStanding"), p.get("maxStanding"))
                if req:
                    out["requirements"].append(req)
                # rank stays the contractor's own: a guild rank is only in requirements
                if not self.is_guild(p.get("factionReputation"), p.get("scope")):
                    out["rank"] = out["rank"] or self.standing(p.get("minStanding"))
                    out["rank_ref"] = out["rank_ref"] or p.get("minStanding")
            elif t == "ContractPrerequisite_CrimeStat":
                out["crimestat"] = [p.get("minCrimeStat"), p.get("maxCrimeStat")]
            elif t == "ContractPrerequisite_CompletedContractTags":
                # Without required tags the count means nothing (an intro only excludes itself once done).
                tags = (p.get("requiredCompletedContractTags") or {}).get("tags") or []
                if tags:
                    out["needs_completed"] = max(out["needs_completed"], p.get("requiredCountValue") or 0)
                    out["needs_tags"] += tags
        return out

    def contract(self, c: dict, generator: str, defaults: dict[str, str], handler: dict | None = None) -> dict:
        handler = handler or {}
        params = {**defaults, **_string_params(c)}
        template = self.template(c.get("template"))
        avail = handler.get("defaultAvailability") or {}
        prereqs = list(avail.get("prerequisites") or []) + list(c.get("additionalPrerequisites") or [])
        where = self.availability(prereqs)
        type_override = ((c.get("paramOverrides") or {}).get("missionTypeOverride")
                         or (handler.get("contractParams") or {}).get("missionTypeOverride"))
        results = c.get("contractResults") or {}
        info: dict = {
            "debug": c.get("debugName") or "",
            "generator": generator,
            "handler": handler.get("debugName") or "",
            "template": template.get("name", ""),
            "type": self.mission_type(type_override) if type_override else template.get("type", ""),
            "title": _title(self.org_text(_loc(self.mission_loc, params.get("Title")), handler, c)),
            "description": _clean(self.org_text(_loc(self.mission_loc, params.get("Description")), handler, c)),
            "contractor": "",
            "faction": self.text((self.record(handler.get("factionReputation"), depth=1) or {}).get("displayName")),
            "illegal": template.get("illegal", False),
            "can_share": template.get("can_share", False),
            "max_players": avail.get("maxPlayersPerInstance"),
            "once_only": bool(avail.get("onceOnly")),
            "systems": where["systems"],
            "locations": where["locations"],
            "rank": self.standing(c.get("minStanding")) if c.get("minStanding") else where["rank"],
            "star_systems": sorted(where["star_systems"]),
            "places": list(dict.fromkeys(where["places"])),
            "max_rank": self.standing(c.get("maxStanding")) if c.get("maxStanding") else "",
            "crimestat": where["crimestat"],
            "needs_completed": where["needs_completed"],
            # Resolved to contracts by build() ("needs": [{id, count}]): the tags a chain needs, and
            # the ones a success gives.
            "needs_tags": where["needs_tags"],
            "grants_tags": [(t.get("tag"), t.get("count") or 1)
                            for r in _find_all(c.get("contractResults") or {}, "ContractResult_CompletionTags")
                            if (r.get("missionResults") or [True])[0]
                            for t in r.get("completionTags") or [] if isinstance(t, dict)],
            "est_minutes": results.get("timeToComplete") if (results.get("timeToComplete") or 0) > 0 else None,
            "deadline_minutes": template.get("deadline_minutes"),
            "stages": template.get("stages", []),
            "flow": template.get("flow", []),
            "cargo": self.cargo(c.get("paramOverrides") or {}) or template.get("cargo", []),
            "salvage_percent": None,
            "rep": None,
            "guild_rep": None,
            "rep_rewards": [],       # [{who, guild, amount}]
            "requirements": [],      # [{who, guild, rank, max_rank, index, ladder}]
            "guild": "",
            "blueprints": [],        # [{chance, items: [names]}]
            "difficulty": "",
            "difficulty_detail": {},
            # Most contracts pay a "calculated" reward the server works out
            # (not in the game files, the description or the log). A few pay
            # a fixed amount, and some add items such as scrip.
            "payout": None,          # {amount, currency: "aUEC" | "merits"} when fixed
            "calculated_payout": False,
            "payout_estimate": None,  # aUEC, for calculated_payout (estimate_payout)
            "partial_payout": template.get("partial_payout", False),
            # [{min, max, multiplier}]: done min–max % of it pays multiplier × the reward
            "partial_bands": template.get("partial_bands", []),
            "items": [],             # [{name, class, amount, vehicle?}]
            # The contract's own list, else its template's (Wikelo's ship recipes keep it there).
            "hand_in": self.hand_in(c.get("paramOverrides") or {}) or self.hand_in(self.record(c.get("template"), depth=6) or {}),
            "rules": self.rules(avail),
            "buy_in": results.get("contractBuyInAmount") if (results.get("contractBuyInAmount") or 0) > 0 else None,
        }
        # The contract's own spawn settings override the template's.
        spawns = {**template.get("spawns", {}), **self.spawn_properties(handler.get("contractParams") or {}),
                  **self.spawn_properties(c)}
        info["combat"] = self.combat(spawns)
        info["enemies"] = self.enemies(spawns)
        for prop in _find_all(c.get("paramOverrides") or {}, "MissionProperty"):
            if prop.get("missionVariableName") == "CompletionPercentage_BP":
                values = [o.get("value") for o in _find_all(prop, "MissionPropertyValueOption_Integer")]
                info["salvage_percent"] = values[0] if values else None
        contractor = params.get("Contractor")
        if contractor:
            info["contractor"] = _clean(self.org_text(_loc(self.loc, contractor), handler, c))
            if info["contractor"].startswith("["):
                info["contractor"] = ""
        if not info["contractor"]:
            info["contractor"] = info["faction"]
        for rep in _find_all(c.get("contractResults") or {}, "SReputationAmountParams"):
            faction_ref = rep.get("factionReputation")
            guild = self.is_guild(faction_ref, rep.get("reputationScope"))
            who = self.faction_name(faction_ref)
            if not info["contractor"] and not guild:
                info["contractor"] = who
            amount = (self.record(rep.get("reward"), depth=1) or {}).get("reputationAmount")
            self.add_rep(info, who, guild, amount)
        # 5.0: rep the game works out when it offers the contract (no amount in the files).
        info["rep_calculated"] = bool(_find_all(c.get("contractResults") or {}, "ContractResult_CalculatedReputation"))
        # Every standing asked for: the contractor's own rank first (on the
        # contract, or a prerequisite), then guild ranks (5.0 career boards).
        own = None
        if c.get("minStanding"):
            own = self.requirement(handler.get("factionReputation"), handler.get("reputationScope"),
                                   c.get("minStanding"), c.get("maxStanding"))
            if own and not own["who"]:
                own["who"] = info["contractor"] or info["faction"]
        reqs = [own] if own else []
        for req in where["requirements"]:
            if own and not req["guild"]:
                continue          # the contract's own standing overrides the generator's
            reqs.append(req)
        info["requirements"] = sorted(reqs, key=lambda r: r["guild"])
        info["rep_rewards"].sort(key=lambda r: r["guild"])
        for req in info["requirements"]:
            if req["guild"] and req["who"]:
                info["guild"] = info["guild"] or req["who"]
        for bp in _find_all(c.get("contractResults") or {}, "BlueprintRewards"):
            items = self.blueprint_pool(bp.get("blueprintPool"))
            if items:
                info["blueprints"].append({"chance": bp.get("chance"), "items": items})
        results = c.get("contractResults") or {}
        info["calculated_payout"] = bool(_find_all(results, "ContractResult_CalculatedReward"))
        for fixed in _find_all(results, "MissionReward"):
            amount = fixed.get("reward")
            if isinstance(amount, (int, float)) and amount > 0:
                currency = {"UEC": "aUEC", "MER": "merits"}.get(fixed.get("currencyType"), fixed.get("currencyType"))
                info["payout"] = {"amount": int(amount), "currency": currency}
        for item in _find_all(results, "ContractResult_Item"):
            entity, amount = item.get("entityClass"), item.get("amount") or 1
            if entity:
                info["items"].append(self.item_ref(entity, amount))
        # Wikelo's (and others') item sets: each set has a weighting; so far every contract
        # has one set, all of it paid. Several sets would be a random pick: then each item gets its chance.
        for award in _find_all(results, "ContractResult_ItemsWeighting"):
            sets = [s for s in award.get("itemAwardStructure") or [] if isinstance(s, dict)]
            total = sum(float(s.get("weighting") or 0) for s in sets) or 1.0
            for one in sets:
                for a in one.get("awards") or []:
                    if isinstance(a, dict) and a.get("entityClass"):
                        ref = self.item_ref(a["entityClass"], a.get("amountToAward") or 1)
                        if len(sets) > 1:
                            ref["chance"] = round(float(one.get("weighting") or 0) / total, 3)
                        info["items"].append(ref)
        info["rank_index"], info["rank_ladder"] = self.rank_index(c.get("minStanding") or where["rank_ref"])
        # the game fills the contractor placeholder with its name; do the same.
        for token, value in (("[Contractor]", info["contractor"]), ("[Reputation Rank]", info["rank"])):
            if value:
                for key in ("title", "description"):
                    info[key] = info[key].replace(token, value)
        profile = (_find_all(results, "ContractDifficulty") or [{}])[0]
        info["difficulty"] = (profile.get("difficultyProfile") or "").rsplit(".", 1)[-1]
        # "Easy_PvE_only_action_3" → level 3, "Easy PvE only action"
        for key, label in (("mechanicalSkill", "mechanical skill"), ("mentalLoad", "mental load"),
                           ("riskOfLoss", "risk of loss"), ("gameKnowledge", "game knowledge")):
            value = profile.get(key) or ""
            m = re.match(r"(.*?)_(\d+)$", value)
            if m:
                info["difficulty_detail"][label] = {"level": int(m.group(2)), "text": _words(m.group(1))}
        if info["calculated_payout"]:
            weights = self.record(profile.get("difficultyProfile"), depth=1) or {}
            weighted = sum((info["difficulty_detail"].get(label) or {}).get("level", 0) * (weights.get(key + "Weight") or 0)
                           for key, label in (("mechanicalSkill", "mechanical skill"), ("mentalLoad", "mental load"),
                                              ("riskOfLoss", "risk of loss"), ("gameKnowledge", "game knowledge")))
            # Not for the event resupply hauls (2025 "Strategic Reserve": Yard Rush, Firesale): their
            # times are placeholders (up to 2,000 min) and nothing confirms the formula there.
            event_haul = info["difficulty"] == "Event_DifficultyProfile" and info["template"].startswith("HaulCargo")
            info["payout_estimate"] = None if event_haul else estimate_payout(info["est_minutes"], weighted)
        return info


    def legacy(self, c: dict, generator: str, defaults: dict[str, str], handler: dict) -> dict | None:
        """an older, "legacy" contract (a generator's legacyContracts). It says little itself;
        its MissionBrokerEntry has the title, contractor, type, a fixed aUEC reward, rep and where."""
        broker = self.record(c.get("missionBrokerEntry"), depth=4) or {}
        if not broker or broker.get("notForRelease"):
            return None
        info = self.contract(c, generator, defaults, handler)
        info["legacy"] = True
        info["template"] = ""
        info["type"] = self.mission_type(broker.get("type")) if broker.get("type") else info["type"]
        info["title"] = _title(_loc(self.mission_loc, broker.get("title")))
        info["description"] = _clean(_loc(self.mission_loc, broker.get("description")))
        giver = _clean(_loc(self.loc, broker.get("missionGiver")))
        if giver and not giver.startswith("@"):
            info["contractor"] = giver
        info["illegal"] = not broker.get("lawfulMission", True)
        info["can_share"] = bool(broker.get("canBeShared"))
        info["once_only"] = bool(broker.get("onceOnly"))
        info["max_players"] = broker.get("maxPlayersPerInstance")
        where = broker.get("locationMissionAvailable")
        if isinstance(where, str) and not info["star_systems"]:
            system, place = self.location(where)
            if system:
                info["star_systems"] = [system]
                info["systems"] = [_place(where.split(".", 1)[-1])]
            if place:
                info["places"] = [place]
        for req in _find_all(broker.get("reputationRequirements") or {}, "SReputationMissionGiverRequirementParams"):
            if req.get("comparison") in ("EqualTo", "GreaterThanOrEqualTo", "GreaterThan") and req.get("standing"):
                info["rank"] = info["rank"] or self.standing(req["standing"])
                if info["rank_index"] is None:
                    info["rank_index"], info["rank_ladder"] = self.rank_index(req["standing"])
                own = self.requirement(req.get("factionReputation"), req.get("reputationScope"), req["standing"], None)
                if own and not any(r["guild"] == own["guild"] for r in info["requirements"]):
                    own["who"] = own["who"] or info["contractor"]
                    info["requirements"] = sorted(info["requirements"] + [own], key=lambda r: r["guild"])
                break
        success = (broker.get("missionResultReputationRewards") or [{}])[0]
        for amount in _find_all(success, "SReputationAmountParams"):
            value = (self.record(amount.get("reward"), depth=1) or {}).get("reputationAmount")
            guild = self.is_guild(amount.get("factionReputation"), amount.get("reputationScope"))
            who = self.faction_name(amount.get("factionReputation"))
            if not info["contractor"] and not guild:
                info["contractor"] = who
            self.add_rep(info, who, guild, value)
        info["rep_rewards"].sort(key=lambda r: r["guild"])
        reward = broker.get("missionReward") or {}
        if isinstance(reward.get("reward"), (int, float)) and reward["reward"] > 0:
            currency = {"UEC": "aUEC", "MER": "merits"}.get(reward.get("currencyType"), reward.get("currencyType"))
            info["payout"] = {"amount": int(reward["reward"]), "currency": currency}
        info["partial_payout"] = bool(broker.get("partialRewardPayout"))
        info["partial_bands"] = self.partial_bands(broker.get("partialRewardPayout"))
        info["cargo"] = info["cargo"] or self.cargo(broker)
        if not info["star_systems"] and broker.get("localityAvailable"):
            systems, places = self.locality(broker["localityAvailable"])
            info["star_systems"], info["places"] = sorted(systems), places
        if not info["combat"]:
            spawns = self.spawn_properties(broker)
            info["combat"], info["enemies"] = self.combat(spawns), self.enemies(spawns)
        info["rules"] = self.rules(broker)
        info["buy_in"] = broker.get("missionBuyInAmount") if (broker.get("missionBuyInAmount") or 0) > 0 else None
        # Tokens the entry fixes to one text ("[Cargo Grade Token]" → "Small").
        fixed = {"[Contractor]": info["contractor"], "[Reputation Rank]": info["rank"]}
        for prop in broker.get("properties") or []:
            if not isinstance(prop, dict) or not prop.get("extendedTextToken"):
                continue
            options = [o for o in (prop.get("value") or {}).get("options") or [] if isinstance(o, dict)]
            texts = {_clean(_loc(self.mission_loc, o.get("textId"))) for o in options}
            if len(texts) == 1 and (text := texts.pop()) and not text.startswith("@"):
                fixed.setdefault(f"[{_token(prop['extendedTextToken'])}]", text)
        for token, value in fixed.items():
            if value:
                for key in ("title", "description"):
                    info[key] = info[key].replace(token, value)
        info["title"] = re.sub(r"\s+", " ", info["title"]).strip()
        return info


def installed_ini(channel_root: Path) -> Path:
    return channel_root.joinpath(*INSTALLED_INI)


def localization_key(channel_root: Path) -> str:
    """Part of the cache key: installing or updating a localization changes
    the names the log shows, so the database is rebuilt."""
    try:
        return f"-{int(installed_ini(channel_root).stat().st_mtime)}"
    except OSError:
        return ""


PAY_PER_MINUTE = 1232.0
PAY_STEP = 1.354


def estimate_payout(minutes, weighted_difficulty: float) -> int | None:
    """The server's calculated reward: minutes × PAY_PER_MINUTE × PAY_STEP ^ (the four difficulty
    levels weighted by the contract's ContractDifficultyProfile), to the nearest 250 aUEC."""
    if not isinstance(minutes, (int, float)) or minutes <= 0 or weighted_difficulty <= 0:
        return None
    return int(round(minutes * PAY_PER_MINUTE * PAY_STEP ** weighted_difficulty / 250) * 250)


def build(game, progress) -> dict:
    """The database from the game files (app.datahub.GameFiles); the hub
    caches it per patch."""
    dc = game.dc
    packed, installed = game.loc, game.installed_loc
    # The game's own names everywhere (an installed StarStrings adds markers: "[!] WiDoW",
    # "… <EM4>[20 Rep]</EM4>"); the installed file only fills keys the packed one lacks.
    ex = _Extractor(dc, {**installed, **packed})

    contracts: dict[str, dict] = {}
    by_name: dict[str, str] = {}
    for rec_name in dc.record_names("ContractGenerator."):
        gen_rec = dc.record(rec_name) or {}
        generator = rec_name.split(".", 1)[1]
        for gen in gen_rec.get("generators") or []:
            # (contractParams are the overrides themselves, not a wrapper of them)
            defaults = _string_params({"paramOverrides": gen.get("contractParams") or {}}) if isinstance(gen, dict) else {}
            # introContracts: a career's first mission (it unlocks the rest).
            stack = list(gen.get("contracts") or []) + list(gen.get("introContracts") or []) \
                if isinstance(gen, dict) else []
            while stack:
                c = stack.pop()
                if not isinstance(c, dict):
                    continue
                stack.extend(c.get("subContracts") or [])
                cid, debug = c.get("id"), c.get("debugName")
                if not isinstance(cid, str) or len(cid) != 32 or not debug:
                    continue
                guid = _guid(cid)
                info = ex.contract(c, generator, defaults, gen)
                info["id"] = guid
                contracts[guid] = info
                by_name.setdefault(debug, guid)
            # the older contracts (MissionBrokerEntry based: fixed pay, mostly hauling).
            for c in (gen.get("legacyContracts") or []) if isinstance(gen, dict) else []:
                cid, debug = (c.get("id"), c.get("debugName")) if isinstance(c, dict) else (None, None)
                if not isinstance(cid, str) or len(cid) != 32 or not debug or c.get("notForRelease"):
                    continue
                info = ex.legacy(c, generator, defaults, gen)
                if info is None:
                    continue
                guid = _guid(cid)
                info["id"] = guid
                contracts[guid] = info
                by_name.setdefault(debug, guid)
    # a legacy contract that names no place is offered where its generator's others are.
    by_generator: dict[str, set[str]] = {}
    for info in contracts.values():
        if info.get("legacy") and info["star_systems"]:
            by_generator.setdefault(info["generator"], set()).update(info["star_systems"])
    for info in contracts.values():
        if info.get("legacy") and not info["star_systems"] and len(by_generator.get(info["generator"], ())) == 1:
            info["star_systems"] = sorted(by_generator[info["generator"]])
    _link_chains(contracts)
    guilds: dict[str, set[str]] = {}
    for info in contracts.values():
        if info["guild"]:
            members = guilds.setdefault(info["guild"], set())
            if info["faction"] and info["faction"] != info["guild"]:
                members.add(info["faction"])
    return {"format": FORMAT, "contracts": contracts, "by_name": by_name,
            "guilds": {g: sorted(m) for g, m in sorted(guilds.items())},
            "blueprint_categories": _blueprint_categories(dc, ex, (packed, installed))}


def _link_chains(contracts: dict[str, dict]) -> None:
    """A chained contract needs earlier ones done: those whose success gives a tag it requires, each
    success adding the tag's count (needs_completed is the total). Tags such as "Intro" are shared
    by many careers, so the givers from its own generator win, then those of its faction."""
    givers: dict[str, dict[str, int]] = {}
    for guid, c in contracts.items():
        for tag, count in c.get("grants_tags") or []:
            givers.setdefault(tag, {})[guid] = count
    for guid, c in contracts.items():
        found: dict[str, int] = {}
        for tag in c.get("needs_tags") or []:
            for g, count in givers.get(tag, {}).items():
                if g != guid:
                    found[g] = max(found.get(g, 0), count)
        for same in ("generator", "faction"):
            narrowed = {g: n for g, n in found.items() if c.get(same) and contracts[g].get(same) == c.get(same)}
            if narrowed:
                found = narrowed
                break
        c["needs"] = [{"id": g, "count": n} for g, n in sorted(found.items())]
    for c in contracts.values():
        c.pop("needs_tags", None)
        c.pop("grants_tags", None)


# The RSI Launcher logs e.g. "Delta update completed (SC LIVE 4.10.3-live.13165946)" and
# "Verifying Star Citizen LIVE 4.10.3-live.13165946 at …".
_LAUNCHER_VERSION = re.compile(r"(?:SC|Star Citizen) (\w+) (\d+(?:\.\d+)+)-\w+\.(\d+)\b")
_release_cache: dict[tuple, str] = {}


def launcher_release(log: Path | None, channel: str, build: str) -> str:
    """'4.10.3' when the RSI Launcher's log names this channel's exact build, else ""."""
    if not log or not build:
        return ""
    try:
        stat = log.stat()
        key = (str(log), stat.st_mtime_ns, stat.st_size, channel, build)
        if key not in _release_cache:
            text = log.read_text(encoding="utf-8", errors="replace")
            hits = [m.group(2) for m in _LAUNCHER_VERSION.finditer(text)
                    if m.group(1).upper() == channel and m.group(3) == build]
            _release_cache.clear()
            _release_cache[key] = hits[-1] if hits else ""
        return _release_cache[key]
    except OSError:
        return ""


def _rsi_log() -> Path | None:
    try:
        from app import settings
        s = settings.current()
        path = s.rsi_log_path or settings.find_rsi_log(s.live_dir, s.launch_path)
    except Exception:  # noqa: BLE001 - settings not loaded (tools, tests)
        return None
    return Path(path) if path and Path(path).is_file() else None


def game_version(channel_root: Path, log: Path | None = None) -> str:
    """'4.10.3 LIVE' for the channel's build: the RSI Launcher log's version for that exact build when
    there is one (since 4.10.3 build_manifest.id's Branch says "4.10.0"), else the manifest's branch;
    "" if the manifest can't be read."""
    try:
        data = json.loads((channel_root / "build_manifest.id").read_text(encoding="utf-8"))["Data"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    channel = channel_root.name.upper()
    build = str(data.get("RequestedP4ChangeNum") or "")
    branch = launcher_release(log or _rsi_log(), channel, build) \
        or str(data.get("Branch") or "").removeprefix("sc-alpha-")
    return f"{branch} {channel}".strip() if branch else ""


def first_seen(channel_root: Path, ids, record: bool = True) -> tuple[dict[str, str], list[str]]:
    """The patch each contract first appeared in, as this PC saw it: ({id:
    "4.10.2 LIVE"}, patches newest first). The game files don't say; the
    first patch recorded counts as "or earlier" for everything in it.
    record=False only reads (e.g. while showing an older patch's data)."""
    path = CACHE / f"first-seen-{channel_root.name.upper()}.json"
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    known: dict[str, str] = seen.get("ids") or {}
    version = game_version(channel_root) if record else ""
    new = [i for i in ids if i not in known]
    if version and new:
        for i in new:
            known[i] = version
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"ids": known}), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    def order(v: str):
        nums = re.findall(r"\d+", v.split(" ", 1)[0])
        return [int(n) for n in nums]
    versions = sorted({known[i] for i in ids if i in known}, key=order, reverse=True)
    return known, versions


# StarStrings-style class/size/grade prefix on component names ("Ind/2/B BroadSpec").
_GRADE_PREFIX_RE = re.compile(r"^[A-Za-z]{3}/\d/[A-D] ")
_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"})


def blueprint_key(name: str) -> str:
    """Blueprint name → lookup key: no class/size/grade prefix, straight
    quotes, single spaces, lower case. A log keeps the names the installed
    localization showed at the time (StarStrings versions differ in prefixes)."""
    name = _GRADE_PREFIX_RE.sub("", name.strip().translate(_QUOTES))
    return " ".join(name.split()).lower()


def _blueprint_categories(dc: DataCore, ex: _Extractor, tables) -> dict[str, str]:
    """Blueprint name (as blueprint_key) -> the game's blueprint category
    ("FPSArmours", "VehicleComponentS2", …). A log can span several
    localizations (before/after StarStrings or a translation was installed),
    so every name the item has in the packed and the installed global.ini is
    added, plus its raw key and class name (what the game shows when the
    installed file lacks the key)."""
    out: dict[str, str] = {}
    for rec_name in dc.record_names("CraftingBlueprintRecord."):
        bp = (dc.record(rec_name, max_depth=2) or {}).get("blueprint") or {}
        entity = (bp.get("processSpecificData") or {}).get("entityClass")
        category = bp.get("category")
        if not isinstance(entity, str) or not isinstance(category, str):
            continue
        category = category.split(".", 1)[-1]
        key = ex.item_loc_key(entity)
        names = [_loc(table, key) for table in tables] + [entity.split(".", 1)[-1]]
        if key:
            names += [key, key.lstrip("@")]
        for name in names:
            if name:
                out.setdefault(blueprint_key(name), category)
    return out


class Contracts:
    """Lookup over the extracted data."""

    def __init__(self, data: dict):
        self._contracts: dict[str, dict] = data.get("contracts") or {}
        self._by_name: dict[str, str] = data.get("by_name") or {}
        self._bp_categories: dict[str, str] = data.get("blueprint_categories") or {}
        self.guilds: dict[str, list[str]] = data.get("guilds") or {}

    def __len__(self) -> int:
        return len(self._contracts)

    def all(self) -> list[dict]:
        return list(self._contracts.values())

    def search(self, text: str = "", **fields) -> list[dict]:
        """Contracts whose title, debug name, contractor or type contain
        `text` (any case), and whose fields equal the given values, e.g.
        search("salvage", contractor="Recco Battaglia")."""
        text = text.lower()
        out = []
        for c in self._contracts.values():
            if text and not any(text in (c.get(k) or "").lower()
                                for k in ("title", "debug", "contractor", "type")):
                continue
            if all(c.get(k) == v for k, v in fields.items()):
                out.append(c)
        return out

    def blueprint_category(self, name: str) -> str | None:
        """The game's category of a blueprint, by the name in "Received
        Blueprint: <name>", e.g. "FPSWeapons" or "VehicleWeaponsS3"."""
        return self._bp_categories.get(blueprint_key(name))

    def find(self, contract_id: str | None = None, debug_name: str | None = None) -> dict | None:
        """By the log's contractDefinitionId, else by its debug name (with or
        without the instance suffix)."""
        if contract_id and contract_id in self._contracts:
            return self._contracts[contract_id]
        if debug_name:
            for name in (debug_name, re.sub(r"_\d+$", "", debug_name)):
                if name in self._by_name:
                    return self._contracts[self._by_name[name]]
        return None
