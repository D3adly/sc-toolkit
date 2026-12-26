# Changelog

What changed in each SC-Toolbox release (called SC-Toolkit until 0.2.x). The newest version is at the top.

## 0.10.0 (2026-12-26)

- **Use telemetry (5.0).** Star Citizen 5.0 can send live data from the game itself to apps on
  your PC: an official option of the game, nothing is read from its memory, and Uplink never sends
  game actions. The USE TELEMETRY switch under IN GAME turns it on in the game's user.cfg (it
  starts with the next game launch). The game asks every app for your telemetry passphrase:
  Uplink uses the one you set in user.cfg, or asks for one the first time (paste the in-game
  passphrase from Options → Comms, FOIP, VR & Head Tracking, or keep a random one, which Uplink
  writes into user.cfg). If the game refuses it, the switch says so and lets you set it again.
  While it's connected, the overlay's Session follows where you are, your ship, quantum travel,
  deaths and jurisdiction from the game directly, and shows your aUEC balance and CrimeStat.
- **Telemetry stays on your PC.** Nothing from the game's telemetry is synced to sc-toolbox.com
  (CIG's rules for apps that use it). Sync online sends only what Game.log records, with
  telemetry on or off: a mission or blueprint goes online once the log confirms it. The switch,
  the passphrase popup and sc-toolbox.com/safety explain what is used and where it goes.
- **This session in My Stats.** A new This session tab, live while you play: game performance
  (FPS, frame, GPU and thread times, video memory), the server and your connection (server FPS
  and frame times, hitches, ping, packet loss, data in and out, shard), your aUEC (balance, change
  this session, what came in and went out), rep per faction and guild, and where you are.
  Performance and aUEC need Use telemetry; missions and rep need the live log.
- **aUEC per session.** With telemetry on, Uplink keeps your aUEC per play session on this PC, and
  My Stats shows it for a session or a period (change, in, out, by session). It's never synced.
- **Rep per faction.** My Stats has a Reputation card (rep by faction and, from 5.0, by guild),
  and the overlay's Session shows the rep you earned this session per faction and guild, next to
  your aUEC. The faction's rep is the number on the mission offer; the guild's share comes from
  the mission database.
- **Server in the overlay's Session.** The Session tab's RECENT column is now SERVER: the shard
  (region, zone and instance, from its id), server FPS (red when low) and frame times, hitches,
  ping, packet loss, data in and out, and your FPS, refreshed every two seconds. Needs Use
  telemetry; the game sends no player counts and no shard name.
- **Mission completed notice.** The overlay's header briefly says when any mission completes or
  fails, also a crewmate's shared mission or one the horizontal band isn't showing.
- **Guild ranks on missions (5.0).** 5.0 groups contractors into guilds (United Resource Workers,
  Mercenary Guild, Interstellar Transport Guild, Academy of Science), and their career-board
  missions need a rank in the guild as well as with the contractor. The Missions tool shows both
  ranks on each card and in the details, says how much rep a mission pays to the contractor and
  to its guild, can filter by guild and sort by guild rep. The overlay's mission details show the
  guild rank and the guild rep too. Missions whose rep the game works out when it offers them say
  "Varies" instead of showing no rep.
- Craft Plans fits the smallest window: the plan's buttons move under its name instead of pushing the Craft column off screen, and ore and material names are never cut short.
- **Mission item rewards:** missions that pay items (scrip, Battaglia's gear, Wikelo's armour, weapons and ships) list them on their card, in a new Items column (the list in its tooltip, sortable) and on the mission's page, where a ship or a craftable item links to its page on sc-toolbox.com. Search finds missions by the items they pay and the items they ask for.
- **Wikelo wants:** a Wikelo mission's page lists every item to bring (with "any one of" options), each with where to get it: its blueprint, the Mining Finder, the missions that pay it (Wikelo Favor) or players selling it on UEX, cheapest first. The overlay's mission details show them too ("Bring"). Missions that pay only in items say so instead of "set when offered".
- Mission names, contractors and item names are the game's own, also with StarStrings installed (no more "[!] WiDoW" or "ATLS Orange Line [20 Rep]").

## 0.9.0 (2026-12-07)

- **The launcher is now called Uplink** (by sc-toolbox.com). Same app, same settings, same account: only the name changed. Updates keep working as before.
- **Overlay hotkeys vs. the game's keys:** Settings now warns when Star Citizen already uses an overlay hotkey (from the game's defaults and your own rebinds), and names the game action that loses the key while Uplink runs.

- Missions show their aUEC pay: the fixed amount, or the game's own calculation from the mission's time and difficulty (most missions). New "aUEC" sort; the overlay's mission cards show it too.
- **Mission Database, redesigned** to match sc-toolbox.com: one filter bar with the kind of mission (Combat, Hauling, Mining & salvage…, with counts) and dropdowns (Contractor & rank, System, Rewards, More) that never scroll inside; cards or a sortable table (with each mission's system). A card shows the contractor, aUEC, rep and blueprints you have / in the pools. Clicking a mission opens its page on a card, with "← All missions" at its top left like My Ships' pages (Esc works too): blueprint pools with the ones you have ticked, pay (and the same mission's pay at other ranks, partial-pay bands, buy-in), how to take it (rank, the chain's earlier missions, cooldowns, what happens if you abandon or fail it, party size) and the work (enemies per stage, cargo, steps, difficulty), then the briefing.
- 386 older missions are in the Mission Database now (mostly Covalex hauling, with fixed pay), and the titles and texts are the game's own, also with a community localization (StarStrings) installed. Salvage claims show their buy-in as negative aUEC.

- Overlay, vertical layout: the tools are now a column of tabs on the screen-edge side of the panel (right, or left when the overlay sits on the left half), with click-through, minimise, layout, slide and ⋯ at its foot. Collapsing slides the panel into the column, so only the tools stay on screen; click a tool (or the slide button) to bring it back.

- Easier first start: the launcher finds your game by itself on first run (any drive, the running game, or the RSI Launcher's own log) and opens Settings only if it can't. It finds the RSI Launcher separately from the game, and every installed channel (LIVE, PTU, EPTU, TECH-PREVIEW, HOTFIX), even when they're in different folders.
- Signing in now turns Sync online on (you can still turn it off).
- Turning the overlay on also turns the live log on, which the overlay's Missions and Session tabs need.
- The overlay switch warns when the game is in Fullscreen instead of Borderless.

- Craft Plans, a new tool: make build plans from blueprints, see the raw ore to mine at your refinery yield and what each item needs, and tick it all off. Plans sync with sc-toolbox.com.
- Build plans (Craft Plans): the overlay has a new Craft tab showing your tracked plans from sc-toolbox.com, with the ore to mine, materials to tick off and crafted pips. Ticks sync back to your account. With several tracked plans, pick one from a list (the band's "n PLANS ▾", or the drop-down on the vertical panel). A plan made on the website shows within a minute while the Craft tab is open.

- **Org events are hidden for now.** The Events tool, its home tile and the overlay's next-op
  reminder are gone from the launcher, and it no longer checks sc-toolbox.com for events.
- **Links to the specialist sites.** A resource picked in the Mining Finder has its prices on UEX,
  and a ship in My Ships opens on SPViewer (flight performance) next to Erkul.
- **"Is it safe?"** Settings links to sc-toolbox.com/safety: what the launcher and overlay read,
  what they change (only when you ask), what they never do, and how to check your download.
  Releases now also come with a SHA256SUMS.txt.

## 0.8.0 (2026-11-25)

The overlay, redesigned: a new horizontal layout along the top of the screen, and a new look made
to sit in the game's own visor.

- **The overlay can lie flat along the top of the screen.** The layout button in the overlay's
  header (a small picture of the layout it switches to, with a turn arrow), or "Switch to
  horizontal layout" in ⋯, turns the tall side panel into a wide, short band, centred at the top
  of the screen, which leaves the game's own side panels free. Each tool has its own view for the
  band: columns you read at a glance, with no scrolling. What you act on is on the band; when a
  list is cut, "+n more ▾" on its title line drops the rest of the same list, and Esc or a click
  elsewhere closes it.
  - Missions: the mission (a list switches it) and how long you've been on it; the current
    objective, large, with what comes next; where, cargo and the other details; the reward and the
    new blueprints it can drop. The mission brief is a click away.
  - Session: where you are, this session's six numbers, blueprints and recent moments.
  - Mining: ore, method and system; the best places (near you first); the picked place's rocks;
    the picked rock's radar signature alone and in groups, and what's in it at what quality.
  - Salvage: your ship (the claim you accepted, or one you pick, with its value); what it's worth;
    the components to take off it, the most valuable first, with sell or dismantle; the cargo aboard.
  - Maps: the guide, its pages and guides for what you're doing. Show guide (or L, or picking a
    guide or page) pulls the whole guide out below the band as a drawer.

  Pick the open tool again, click the small tab in the middle of the band's lower edge, or press
  Esc to fold the band down to its header row, which then shows a one-line summary; the tab stays
  in the same place to unfold it. Drag the band to the top or the bottom of the screen (it stays
  centred and sits flush against the edge), drag its left or right edge to change its width, and
  choose its height (S, M or L) in ⋯.
- **A new look, made for the game's visor.** The band hangs from the edge of the screen like a
  visor rim: wider at the screen edge, its sides angled in, with a thin glowing cyan rim. The side
  panel is a plate with two cut corners and the same rim, its tools as tabs along the top and the
  status and buttons on a row under them. Everything inside matches: lists, mission cards,
  dropdowns, filters, buttons, the "Following your game" line, the Maps viewer, the "Waiting for
  Star Citizen" card, scrollbars, and the lists and ⋯ menu that open from the overlay. In
  click-through mode the rim just dims. The launcher's own window keeps its look.
- **Snaps flush to the screen edges.** Dragged near an edge (the sides, the top or the bottom), the
  side panel now sits right against it, with no gap; so does the band at the top or bottom.
- **The side panel keeps the size you give it.** Every tool opens at the same size, and only
  dragging its corner changes it: switching tools, opening ⋯, minimising or the large Maps view no
  longer resize it or change the size it comes back to. It now starts taller (about ¾ of the
  screen), and a landscape Maps guide no longer widens it (L still shows it large).
- **The side panel folds up, not down.** Closing a tool or minimising keeps the panel's top edge
  where it is (it used to drop to the bottom of a tall panel), and opening a tool unfolds it
  downwards from there. The minimise button is now an arrow up to a line.
- **The Galaxy and the Liberator show as flight-ready, with their stats and loadouts.** Star
  Citizen 4.10.3 made both flyable, but the ship list (the Star Citizen Wiki, and even RSI's own
  ship matrix) still called them concepts and linked no game ship, so My Ships had no details or
  loadout slots for them. SC-Toolbox now checks the game files after a patch: a ship that's in
  the game as a player ship with its own paints counts as released, whatever the ship list says.

## 0.7.1 (2026-11-13)

- **Star Citizen 4.10.3: the Hammerhead and the Constellation Andromeda and Aquila show their
  details and loadouts again.** The patch replaced these ships in the game files with their
  reworked versions, so My Ships showed them without a loadout or stats and the loadout editor
  had no slots. The Hammerhead Best In Show Edition and the Constellation Phoenix Emerald (now a
  paint on the standard ship) are back too.

- **Missions first seen in 4.10.3 say 4.10.3**, not 4.10.0: the game's own files stopped naming
  the patch, so SC-Toolbox now reads it from the RSI Launcher's log.

- **No more grey placeholder pictures in My Ships.** For ships the Star Citizen Wiki has no real
  picture of yet, the RSI store picture is used instead.

- **Built on Python 3.15 and Qt 6.12.** Running from source now needs Python 3.15 (Fedora 45 and
  distros based on it moved to it, which stopped the old setup from starting): recreate `.venv`
  and install `requirements.txt` again. Downloaded builds bring their own and need nothing new.

## 0.7.0 (2026-10-28)

- **Loadouts in My Ships.** Opening a ship now opens its loadouts, the same editor as on
  sc-toolbox.com: the ship's banner with its loadouts and the four numbers that matter
  (firepower, alpha, shields, quantum), the power ring on the bus of parts (weapons above,
  systems below; big ships stack guns and missiles in lanes), and a tray of parts that fit the
  slot you pick. Point at a part to preview it on every number; Buy or Craft puts it on (Stock
  for the ship's own). Changing Stock starts a new loadout; every change saves at once and can
  be undone (Ctrl+Z). *All that fit* compares everything side by side (search, sort, pin up to
  three); *Set quality* picks crafting qualities with how often finds reach them. *Shopping &
  crafting* plans the buy run (fewest stops or lowest price, or a shop of your own per part) and
  the craft list (materials, quality odds, how much ore to mine, a link to the Mining Finder);
  save the list to tick things off. Rename, duplicate, delete and share links from the loadout's
  menu. *Ship info & stats* keeps the old details page.

- **Removing a ship with loadouts asks first**, naming the loadouts that go with it (and which
  are shared: their links will say they were removed).

- **Loadouts sync with sc-toolbox.com.** Loadouts you make for your ships (here or on the
  website) stay the same on both, like My Ships: the newer edit wins, removals carry over, and
  shopping ticks and a saved shopping list go along. Removing a ship removes its loadouts on
  both sides. Signed out, loadouts stay on this PC and go online with My Ships at your first
  sign-in.

## 0.6.0 (2026-10-17)

- **Events: your orgs' ops in the launcher.** A new tool (rail and home screen) with a month
  calendar, the agenda (filter *I'm in* / *Has room*) and the op you pick: its countdown, how
  many pilots, gunners and ground team it still needs, the formation with every seat, the
  briefing (muster point, comms). Take a seat by clicking it, or join by role: *Fly a ship*
  offers the organizer's free ships and yours from My Ships (it goes where it fits), *Crew a
  turret* and *Ground team* find the seat for you, *Backup* puts you on the bench. Leave or move
  any time; holding a seat that clashes asks once whether to move. Planning events (and drafts)
  stays on sc-toolbox.com: *Plan an event* opens it. Needs the online sign-in; orgs come from
  your verified RSI account.

- **Overlay: a reminder for your next op.** Signed up for an op in the next three days? A line
  under the overlay's bar shows it with a countdown, also in one-line mode. Click it for when,
  your seat, the muster point, comms, who's still missing and the briefing, and *Open in
  SC-Toolbox*.

## 0.5.1 (2026-10-16)

- **Joystick Bindings: two more VKB models.** *Gladiator EVO SCE (Premium) — Right* has the
  analog mini-stick in the A1 spot (slots for both its hat mode and its analog mode), the C1
  thumb hat and the rapid-fire trigger (up and down). *Gladiator EVO SCE (Standard) on Omni
  Throttle — Left* is the Standard grip on the Omni Throttle Adapter, with the gimbal shown as
  the throttle. Pick them under STICK (the game names the sticks the same, so they aren't chosen
  for you). When you switch a stick to another model, the buttons you already identified stay
  for the controls both models share. The En1 encoder on every VKB model no longer asks for a
  press it doesn't have.

- **Fix: My Ships listed remote turret guns as the pilot's.** Remote turrets (the Polaris's rear
  ones, the Carrack's, Reclaimer's, Hercules', Redeemer's…) are typed like ordinary gun mounts in
  the game files; their guns now show under Turrets, so the Polaris has no pilot guns. A
  one-crew vehicle (the Storm tank) keeps its turret as the driver's weapon. (The ship data is
  read again once after the update.)

## 0.5.0 (2026-10-14)

- **Overlay: panels follow your game** (with LIVE LOG on). **Salvage** opens on your active
  claim: its difficulty, with the claim's ship open and marked *Your claim*. **Mining** opens on
  the system you're in, with where you are and the places around it first (*You're here*, *Near
  you*). **Maps** suggests the guides for your missions and location (for example Tactical Strike
  Groups at a TSG station). A line at the top of each says what it follows, with *Stop* to turn
  it off for that panel (remembered); nothing switches while the pointer is over the panel, it
  waits until it leaves. **Missions:** the possible blueprints you don't have yet stand out,
  named on the card and listed first when you open it.
- **Overlay: sizing and no cut-off text.** New **Settings → Overlay size** (90–150 %), apart
  from the launcher's own size; *Automatic* makes it larger on 1440p (115 %) and 4K (150 %)
  screens. Mission titles and objectives wrap instead of being cut off. **Session** fits its
  height to what it shows and lines up its labels and values, with the times of blueprints and
  recent moments on the right. **Maps** fills the panel's width (scroll down the guide; *Fit*
  switches to the whole page), widens the panel for landscape guides, and **L** or ⤢ shows a
  guide large, over most of the screen (Esc goes back).
- **Overlay: placing it.** Drag it by its bar or status line (not only the ⠿ grip); it snaps
  to the screen's edges. **⋯ → Move to** puts it in a corner or the middle of a side in one
  click, **⋯ → Reset position** (also *Reset its position* in Settings) brings it back, e.g.
  after changing monitors. A panel opens towards the free side of the screen, so a bar at the
  bottom or on the right opens upwards or leftwards and never goes off-screen; the position is
  kept per screen setup.

- **Overlay: Mining and Salvage in the new look**, built from the same parts as the launcher's tools:
  - **Mining:** pick an ore and the places list straight away, best first, each with how many of
    its rocks carry the ore (with a bar to compare) and the best average quality there. A place
    opens the launcher's place card: rock types with spawn chance and rarity, radar signatures,
    and every rock's composition with share and quality odds spelled out (the overlay has no
    tooltips).
  - **Salvage:** the launcher's ship rows: name, a bar of components vs cargo and the net value;
    open one for the fee, every part with the price it counts at and whether to sell or
    dismantle it, and the cargo aboard.

- **Mission Database: more filters** (under More filters, like the website's): **faction**, **place**
  (planets or places a mission is limited to, e.g. Pyro I or Rustville), **rank range** (the step on the
  contractor's ladder it needs, 0 = the first) and **Added in** (the patch it first appeared in). The
  game files don't say when a mission was added, so the launcher notes it per patch from now on: the
  first patch you open it on lists everything as "or earlier". The details show the places, the rank's
  step and the patch too. The star system filter now also knows missions offered at a place in a system.
  (The mission data is read again once after the update.)

- **Fix: the first Sync online could skip your ships.** If that first sync failed (for example
  because the sign-in still had to be renewed), the ships already in the launcher weren't sent on
  the next try. They now go up once the first sync actually succeeds.

## 0.4.0 (2026-10-14)

- **New: Sync online** (signed in, under Live log and in Settings → Online account). It keeps
  sc-toolbox.com up to date, and sc-toolbox.com is where everything is kept:
  - **Stats and blueprints:** at start, every LIVE and HOTFIX game session the website doesn't have
    yet (or has an older copy of) goes up, as a summary (counts, finished missions, blueprints
    received; never log lines). While you play, the current session follows: within seconds of a
    new blueprint, otherwise every few minutes and when the game closes. Sending a session again
    replaces it, so nothing is ever counted twice, and nothing online is removed when this PC has
    fewer logs (after a reinstall, or when the game deleted old ones).
  - **Blueprints you have** (Mission Database, overlay) now also count your online collection: ones
    received before a reinstall, and ones you marked owned on the website.
  - **My Ships syncs both ways.** Edit it in the launcher or on the website; per ship the newer edit
    wins. The first sync pairs ships both sides already have, one for one (two Cutters here and one
    online make two, not three), and after a reinstall your hangar comes back from the website. Each
    account has its own list; signed out, the launcher keeps a local one.
  - Sync needs the live log: turning it on turns the live log on, turning the live log off stops
    sync. It needs permissions older sign-ins don't have: *Sign in again* under the switch.
  - HOTFIX counts as the same game universe as LIVE for blueprints (another build of LIVE).
  - This PC's game stats belong to one player: the first account that syncs them. Signed in with
    another account, sync keeps that account's own My Ships but doesn't send it your game stats;
    Settings → Online account can hand them over (for example to a new account of yours).

- **Online account in the title bar:** *Sign in* is a quiet button with a person icon; while it
  waits for your browser it says *Signing in… · Cancel*. Signed in, your avatar and name open your
  profile on sc-toolbox.com, and the ▾ next to them has Sync online, Account settings, *Switch
  account* and Sign out. When sc-toolbox.com can't be reached, the avatar dims and says *offline*.

- **A new look, the same on every tool.** Every tool now has the same layout: a header with what it's
  for and where its data comes from, one filter bar, a result line with the count and your active
  filters (click ✕ on one to remove it, or *Clear filters*), then the results. Explanations that used
  to fill the screen are behind *How to read this*. The colours now mean the same thing everywhere,
  and on the website: amber is the one main button, steel blue is what you've selected, green is the
  best value or something you have. The text is now Inter, bundled with the app, and numbers line
  up in columns.

- **A tool rail on the left replaces Back.** Every tool, the launch screen and Settings are one click
  away from anywhere, and a light at its bottom shows the game's state: Ready, Launcher (the
  RSI Launcher is open) or In game. It follows the running programs, also when you started the game
  without SC-Toolbox or before it, and START says so instead of trying to launch a second copy; signed in, the title bar shows your avatar and name; the window no longer resizes when you switch. Tool pages dim the wallpaper so
  tables are easier to read.

- **Salvage Claims:** one table with a single header row; the best net value is green, and a bar
  shows each ship's value split into components and cargo, so they can be compared at a glance.

- **Mining Finder:** places are sorted by the best chance of finding the ores you picked, with that
  chance on each card. The ore you picked stands out and the other rocks fade back; the single-rock
  radar signature (RS) is bold. The resource list shows each ore's rarity and how many places have it.

- **New: Mission Database** (the Missions tool). Every mission in the game files: search by name,
  contractor or the blueprints it rewards; filter by system, type and contractor, and under *More
  filters* by legal or illegal, events, rewards (blueprints, fixed pay, items) and the work (ship
  or on-foot combat, cargo, repeatable, not part of a chain); sort by most rep, most blueprints,
  quickest, easiest and more. Click a mission for its details: description, rank, rewards, cargo,
  time, difficulty, stages and the blueprints it can give. **Blueprints you don't have** is worked out
  from your own game logs, without signing in. Event missions are hidden until you pick the event,
  as on the website.

- **The launch screen** shows each tool with one line on what it's for and a live line (how many
  missions and locations the game has, your ship count, saved binding profiles…), plus a **Last
  session** card: time played, missions done, blueprints and deaths. The link buttons are now a
  compact group, and *sc-toolbox.com* has its own tile for the Blueprint and Ship databases.

- **Links between tools:** from a mission's details, *Find this ore in the Mining Finder*; from the
  Mining Finder, *Missions with this ore*; from a salvage claim ship, its page in the online Ship
  Database. Every tool's header links to its website version.

- **Overlay, easier at a glance:** the tools are labelled under their icons, with their key (1–5
  while the overlay has the keyboard). A line under the bar always shows whether click-through is on
  and names whatever the pointer is on, so nothing needs a tooltip. Opacity now fades only the
  background, never the text. Opacity, Hide and Settings moved into a ⋯ menu inside the overlay.
  New: **minimise** the overlay to one line with your current objective (it wraps rather than
  widening the overlay), how long you've been on it, and where you are. Mission cards show the current objective first, larger; blueprints received this
  session show which mission they came from.

- **My Ships, Maps, Joystick Bindings, Settings and What's new** have the same header and filter
  bar as the other tools. Settings has a short list of its sections on the left. My Ships shows fleet totals (pledged, in game, in concept, cargo) and your
  filters as removable chips. Joystick Bindings asks before leaving with unsaved changes.

- **My Stats:** new *Last 30 days* and *Last 7 days* periods next to All time and Last session, four
  headline figures at the top, and the longest lists as top-5 bar charts with *Show all*.

## 0.3.0 (2026-10-13)

- **SC-Toolkit is now SC-Toolbox.** Only the name changes: your settings, saved data, sign-in and
  hotkeys stay as they are, updates keep arriving the usual way, and the website is now
  https://sc-toolbox.com.

- **Windows: the .exe now carries its details** (Properties → Details: SC-Toolbox, version,
  description). Files without them are more often flagged by mistake by antivirus programs.

- **Online account (optional):** *Sign in* at the top right (next to ⚙), or Settings → *Online
  account*, signs the launcher in to the SC-Toolbox online service with Discord, in your browser. Once
  signed in, your name shows there instead. The launcher never sees a password: it gets a sign-in
  that's kept in your system's password store (Windows Credential Manager, or KWallet / GNOME Keyring
  on Linux), so you stay signed in after a restart. *Sign out* ends it on the service too. Nothing
  changes if you don't sign in. The service is sc-toolbox.com, built in (no address to set).

- **Fix: ship list refresh failing with "got 298 of 299".** The Star Citizen Wiki's ship pages
  could repeat some ships and skip others, so the download was refused as incomplete. The list is
  now fetched in a stable order.

## 0.2.1 (2026-10-04)

- **Joystick bindings: Logitech / Saitek X56 H.O.T.A.S.** The bindings view now draws the X56 stick
  and throttle (Saitek *X-56 Rhino* and Logitech-branded units), with Logitech's product photos
  (downloaded on first use, not bundled). The X56's button numbers are fixed, so every control
  shows its bindings right away; *Identify the rest* asks only for the few inputs that can differ
  (throttle H/I, SLD, mini-stick click, mode switch). A HOTAS shows as STICK / THROTTLE, throttle
  first.
- **Joystick photos download only when needed:** the view fetches a model's photo the first time a
  device uses that model, instead of every model's photo up front.

## 0.2.0 (2026-10-02)

- **My Ships** (new tool): your hangar as a grid of ship cards. Add the ships you own from a list
  of every ship, including ships still in concept and ones you can only get in game, and mark
  each as pledged (gold outline) or bought in game (blue outline). Filter by role, size, purchase
  and status; give a ship your own name and note its insurance. Ships in concept show their
  loaners, and released ships have an **Erkul** button that opens them on erkul.games. Each card
  shows the ship's cargo; click it for the ship's details: its default loadout (weapons, turrets,
  missiles, systems) and stats (speeds, shields and hull, power and cooling, quantum and fuel),
  read from your game files. Ship list and pictures: Star Citizen Wiki.
- **Game updates handled for you:** SC-Toolkit reads the game files once per game version, in the
  background, for every tool at once (before, each tool read them again the first time you opened
  it). It notices game updates from the RSI Launcher's log (new setting, found automatically): while
  an update installs, the tools and the overlay keep the previous version's data, and as soon as it's
  done they switch to the new one, without a restart.
- **Settings → Refresh data:** reads the game files again and downloads whatever is due, if
  something ever looks wrong.
- **Layout:** the IN-GAME OVERLAY and LIVE LOG switches moved to the left panel (under IN GAME); the
  In-game Overlay tile moved to Settings (with an *Open the overlay* button).
- **Downloads only when needed:** the ship list is refreshed weekly, the salvage spreadsheet and UEX
  prices at most once a day, all at startup. A small line under the launch status shows what
  SC-Toolkit is doing.
- **My Stats → Blueprints:** a clear note that this is a log of the blueprints you received (since your
  oldest game log), not your blueprint collection. Only LIVE counts now: blueprints received on PTU,
  EPTU or Tech Preview were mixed in before. Blueprints are sorted into the right types more reliably
  (names from before or after installing StarStrings or a translation now match), and ones the
  current game no longer knows are sorted by their name instead of landing in Other.
- **Overlay mission cards:** "blueprints owned" only counts blueprints from the server you're playing on.

## 0.1.1 (2026-10-02)

- **Updates from inside SC-Toolkit.** It checks GitHub for a new version once a day; when there is
  one, an *Update* button shows next to the version at the top. One click downloads the new version,
  checks it and restarts SC-Toolkit. Turn the check off, or opt into beta versions, in Settings.
- **What's new:** click the version at the top to see this list.
- **Keybind backups:** no more new backup after every game session when nothing changed. The game
  saves the speed limiter's last value with your settings, and that counted as a change.
- **Linux:** the downloadable AppImage now has the layer-shell overlay on KDE Plasma (Wayland), so
  clicking the overlay no longer hands the focus back to the game.

## 0.1.0 (2026-10-01)

The first stable release, the same as 0.1.0-beta.6.

- **START** opens the RSI Launcher and backs up your keybinds every time the game closes. Restore a
  backup or a saved binding profile with *LAUNCH WITH*.
- **Joystick Bindings:** see and edit what every button of your sticks does, save it as a profile.
- **Salvage**, **Mining** and **SC Maps** tools, built from the game's own files.
- **My Stats** from your Game.log: missions, blueprints, ships, refining and play time.
- **In-game overlay** (F7 / F8): Missions, Session, Maps, Mining and Salvage on top of the game,
  without touching the game process.
- StarStrings translation updater, GameGlass shortcut and quick links.

## 0.1.0-beta.6 (2026-10-01)

- **My Stats** (new tool): missions, blueprints by type, ships, refining and play time from your
  Game.log, for all time or the last session.
- **LIVE LOG** switch: SC-Toolkit follows Game.log while you play.
- **Overlay Missions tab:** your active missions with contractor, rewards, combat tags and the next
  objective; the mission that just changed is highlighted. **Session tab:** what happened this session.
- Overlay on KDE Plasma (Wayland): clicks no longer hand the focus back to the game.
- Windows: overlay hotkeys should now work while the game has focus (needs testing).
- HOTFIX channel support.

## 0.1.0-beta.5 (2026-09-30)

- Windows: overlay hotkeys work.
- Overlay: compact Mining and Salvage panels; fixed a crash when opening a mining location; tool
  panels no longer cut off their header buttons.
- Overlay log on Windows (`overlay.log`) for troubleshooting.
- Maximise / restore button for the launcher window.

## 0.1.0-beta.4 (2026-09-29)

- **In-game overlay:** an always-on-top window over the game (Borderless mode) with Maps, Mining and
  Salvage panels, opacity, click-through, and an IN-GAME OVERLAY switch.
- Hotkeys F7 (overlay) and F8 (click-through), changeable in Settings; KDE global shortcuts on Plasma.
- Minimises to the system tray.
- New app and tool icons.

## 0.1.0-beta.3 (2026-09-29)

- New look: gold and slate theme, three-column main screen with tool tiles.
- Keybinds are backed up every time the game closes; CLOSE can't kill a running game.
- SC Maps opens inside SC-Toolkit.
- Joystick Bindings: *Unassign all*.
- Readable dialog buttons.

## 0.1.0-beta.2 (2026-09-29)

- Joystick live input on Windows and Linux (SDL2): press a button to find its binding.

## 0.1.0-beta.1 (2026-09-29)

The first public test version: START with keybind backups and profiles, Joystick Bindings,
Salvage, Mining, StarStrings updater, quick links and Settings, for Linux and Windows.
