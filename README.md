# EVE PI Template Generator

A desktop tool for EVE Online players that generates ready-to-import Planetary Interaction (PI) installation templates, and plans how many planets a production target takes. Based on the original spreadsheet by Razkin.

> **Heads-up:** the web version of this tool is where development happens first. Both share the same colony engine — the generators are tested against each other, so a colony both tools can build comes out identical — but new features reach this desktop tool later, and it may run a version or two behind.

![A Coolant factory colony on a Barren planet](2.png)

The window has a rail down the left with five destinations: **Build** (the settings and the planet), **Planner** (the planets a production target takes), **Library** (your saved colonies), **Proximity Scout** (find a planet to build on) and **JSON** (paste a colony in, copy one out).

## Features

### Building a colony

- **Starts empty** — Nothing is chosen on arrival, and choosing a product does not choose a chain or a planet type for you. A setting you did not pick should not read like one you did
- **No Generate button** — The panel computes a full colony on every change. Pick product, chain and planet type and the colony is drawn, priced and complete
- **One window, two halves** — A compact settings column on the left, the colony it describes on the right. Change a number and watch the planet answer
- **A window that fits itself** — The height follows what there is to show, so a colony is never behind a scrollbar. Only if the screen runs out does the text size step down, in 5% increments and never below a floor — growing the window is always tried first
- **Template Generation** — JSON templates for any PI product (P1–P4) across all planet types and Command Center levels (0–5)
- **Nine Production Chains** — `P0→P1` by extraction, `P0→P1` in a factory (bought P0, no extractor), `P0→P2`, `P1→P2`, `P1→P3`, `P2→P3`, `P1→P4`, `P2→P4`, `P3→P4`
- **Colonies sized to work, not just to fit** — Factory counts follow what the extractors actually produce and how often you are willing to collect, rather than filling the CPU budget with factories that would starve. Each colony is then measured as laid out, every link at its real length, and one that would go over the Command Center's CPU or power gives up a structure before you ever see it
- **Output per hour** — Build a factory colony to a rate instead of to the Command Center, in whole production sets (Camera Drones: *Most that fits — 12/h*, *9/h — 15 factories*, *6/h*, *3/h*). A rate the colony cannot reach stays selected as *(asked)* and the panel says what was built instead. On a colony you arranged by hand it adds or removes whole sets in place, keeping your storage and your moves, and the storage suggestion never trades a set below it. Offered on `P1→P2`, `P1→P3`, `P2→P3`, `P2→P4` and `P3→P4`
- **4 pads setup** — One checkbox lays a `P1→P2`, `P2→P3` or `P3→P4` colony out on four launch pads, each routed to every factory: unload into any pad and every factory draws from all four. The line under the box says what it does before you tick it, greys it with the reason when the colony cannot take four pads, and a ticked box that stops fitting stays ticked and says in orange that the usual pads were built instead
- **Material sources** — On `P0→P2`, each P1 input says where it comes from (*"Water — from Aqueous Liquids"*) and can be switched to *haul in*. An input the planet cannot dig is ticked and locked. Hauling both in is simply `P1→P2`, and the chain switches to say so
- **Counters in the units the colony is built in** — On `P0→P2` a factory is a set: each Advanced Industry Facility brings its Basic ones with it, and an extractor set is one extractor per raw material dug. The fields are named *Advanced* and *Ext sets*, and one arrow click adds one whole set
- **Manual override with live validation** — Set exact structure counts yourself, arm length included; the layout panel reports CPU, power, link load, material balance and how long storage lasts instead of silently refusing
- **Nothing is ever stacked** — Every colony the generator can build is checked against EVE's minimum spacing. EVE refuses to import a colony with structures touching, so the generator is the only place that can prevent it
- **Colony shapes** — The same colony, re-laid as a `#`, a star, a grid, a plus, a diamond, a ring, a spiral or the letters *PI*. The list offers only the shapes that colony can actually take, four pads included, and **Standard** returns the engine's own layout byte for byte
- **Routes that drain the right pad first** — Every factory pulls from its own launch pad before any other, so multi-pad colonies consume in parallel instead of emptying one pad while the rest sit full

### On the planet

- **Visual Preview** — The colony drawn on real planet artwork, at a fixed scale so buildings keep their size no matter how big the colony gets. Cyan links flow along their dashes, extractors wear their head count, and anything placed too close wears a red ring
- **The client's own structure icons** — Launch pads, storage, extractors and the three factory tiers wear the glyph EVE draws in the PI window, tinted white, red when crowded, and pale when a hover fades them. Without them the map falls back to vector glyphs
- **Hover a structure** — Everything unrelated fades, its routes light up in per-commodity colours, its name follows the pointer, and the full detail (what it produces, what it consumes, per cycle) docks in the corner of the map instead of covering the routes you are trying to read
- **Collection interval on the planet** — 6h to 168h, on a draggable bar over the map, because its answer is written there: the drop-off panel and "storage lasts"
- **Drop-off runs / Factory timer** — A floating, foldable panel. For a colony you feed: when the pads jam, in EVE time and local time, and the exact load to bring and to collect. For a colony that mines: how long it keeps producing after the extractor heads stop
- **Supply notice** — When the extractors and the factories disagree, the planet says so in numbers (*"The heads pull 60,000/h and the factories eat 18,000/h"*) with a button that adds or removes exactly the factories — or factory sets — that close the gap
- **Storage suggestion** — When storage runs out before the interval you asked for, the planet offers the fix as a button: *"Add 2 storage facilities — lasts 175.4h"*. When no storage facility fits the budget, it offers to trade the fewest production sets for storage, and says what share of the output that keeps. When nothing can be traded, it offers the same product built from the tier above
- **Move structures by hand** — Drag any building on the map; CPU and power update *during* the drag. Crowding is shown, never refused — landing on a neighbour is your call, the same way an over-budget colony is
- **Settings that edit rather than replace** — Radius and Command Center level re-price the colony without moving anything; the counters edit it in place and keep every structure you positioned yourself. Only product, chain and planet type describe a *different* colony, and only those rebuild it
- **Reset template** — Brings back the colony the generator made, dropping moves, added or removed structures and applied suggestions, while keeping every setting in the panel
- **Route storage** — Links every launch pad and storage facility to the factories it can feed. For storage that arrived without routes: an imported colony, or one placed in game
- **Start over** — Empties the planet and returns all six steps to their opening state, asking first only if you have unsaved hand-arranged work

### Reading the numbers

- **Bill of Materials** — One factory's recipe, plus the whole colony's throughput both per hour and **per collection trip** — what it extracts, what you must haul in, what you collect. The per-trip column is the number you load a hauler against, and it is capped at what storage actually survives: ask 48h of a colony that jams at 33 and it says so and computes for 33
- **Intermediates** — What a multi-stage colony makes and uses on the planet, made and used per hour side by side. A pair that differs is the gap that HAUL IN or COLLECT carries
- **Routes table** — Every route in the template, in the order EVE reads them, with its commodity, quantity and the structures it passes through. Folded by default; a P1→P3 colony carries over 60
- **What the game will refuse** — A link over 1,250 m³/h names itself, with the level to upgrade it to in game and what that costs in CPU and power. A route through more than 7 structures is called out in red: EVE builds every other route of the template and silently drops that one. Structures closer than the minimum spacing are listed by number, and a colony over budget names the Command Center level that would carry it
- **Repair for EVE** — One button for what can be fixed without moving or removing a structure: a route that is too long loads or unloads at the nearest launch pad or storage instead, and an overloaded link is written into the template at the level it needs, so it arrives in game already upgraded. The button says what it will do before you press it (*"Repair for EVE — reroute 3 routes, upgrade 1 link"*) and is not shown when there is nothing to repair
- **Extraction coverage** — When a colony runs more factories than its heads support, the BOM says so in words (*"6 of 7 factories are fed by extraction; the rest need 2,000/h of Planktic Colonies hauled in"*)

### Other ways to build

- **Ways to build this** — For a P3 or P4, every way one planet can build it: which inputs it makes and which a hauler brings. Each row is generated and costed — Command Center load, output per hour, m³ hauled per hour and per unit, how long a full load runs — and clicking one builds it on the planet
- **Assign P2 per factory** — For `P1→P2`, give each Advanced Industry Facility its own P2 on the proven layout: only the schematics and route payloads are rewritten, never the pins, links or route paths. The window opens at the size its content needs, with the factory pickers in two columns on a large colony

### Planning a production target

- **Planner** — Say what you want to make and how many per hour (any P1 to P4, several at once), and it lists every kind of planet the target takes in **one section per chain**, extraction first and P4 last — each section with its **Total**. Every row says what it makes, on which planet type, its output, the planets needed (exact, two decimals, like a spreadsheet) and the planets to build. Totals across the top for planets, factory planets, extraction planets and characters, at your planets per character. *Where to build* names a real planet near your start system for every colony, each with its own template at its real radius
- **Build or buy** — Two buttons per tier: *Extract* or *Buy* for P0, *Build* or *Buy* for P1 to P3, and a box per product to buy only that one. A tier you build goes on separate planets or on the same planet as the tier that uses it. What you buy takes its planets out of the plan, with the ones that only fed them, and lands on a **To buy** list: units per hour and per day, and the m³ to haul
- **Every planet is a real colony** — By default each row is the colony Build generates for it, at your Command Center level and yield on a 5,000 km planet, so no count is an estimate of some other layout. **Copy JSON** puts its template on the clipboard; **Open in Build** puts that very colony on the planet. The plan stays where you left it on the way back
- **Your own colonies in the plan** — A row's **Template** menu offers *Auto-generated*, the colonies of your library that run that row's chain and make its product, and *Paste JSON…*. A pasted colony is read as it lands: it says what one planet of it makes per hour, or it is refused out loud — unreadable JSON, a colony that makes something else, or one of another chain, with what to change in *Build or buy* to use it. The plan then counts that colony as it is, and Open in Build opens it untouched
- **Said out loud** — What a planet imports comes from planets of its own on the tier below, a by-product nothing uses is shown on its row (*"Also makes 15 Oxides/h that nothing in this plan uses."*), and a P2 that no planet type can extract on its own is made from P1, with a note saying why
- **Customs tax** — Per hour and per month, on the game's fixed value per tier, for everything that leaves and enters a planet, at your rate. No prices and no network

### Finding a planet, keeping a colony

- **Proximity Scout** — Scans every system within N jumps and lists their planets with type icons and radii. Runs entirely from a bundled SDE snapshot (8,490 systems, 67,693 PI planets): no network, no ESI outage, a 4-jump scan in under a millisecond. Choose the P1 you mean to extract and the planet filter narrows to the types that carry its raw material. Click any planet to build for it, with its type *and* radius carried across
- **History** — Always on. Every build, every applied suggestion and every hand-made move is recorded, so stopping and coming back is not a decision you have to make in advance
- **Library** — Your own colonies as cards: chain, planet, structure count, save date and a breakdown, all readable without opening anything. Search filters on name and comment. Load, Edit or Delete. The Planner offers them on the rows they fit
- **Opening a template fills the panel** — Product, chain, planet type, radius and Command Center level are derived from the colony itself, never from its file name or comment, so a template from a forum post reads correctly too
- **JSON workspace** — Import from file, paste or clipboard; export by copy or file. Everything lands on the Build stage with the panel filled in
- **A pasted colony is checked as it opens** — If EVE would refuse or alter part of a template that came from somewhere else, the planet says so before you carry it into the game (*"EVE would refuse or alter part of it: …"*), and the layout panel says what to do about each point
- **Colonies built by hand open too** — A link that closes a loop through launch pads or storage (a factory placed on two pads, three pads linked in a triangle) is legal in EVE, so it is read as it is: the counters, Route storage and the suggestions all work on it
- **Themes and text size** — 23 EVE faction colour schemes, plus a text-size setting (80–200%) that scales every font and the panels drawn around them
- **System Tray** — Minimize to tray; click the icon to restore

## Screenshots

| | |
|---|---|
| ![The Planner: what to make, then build or buy each tier](18.png) | ![The plan's totals and its extraction section, one row per P1](19.png) |
| **Planner** — 12 P4/h from three products, then *Build or buy*: a line per tier, P0 first, with a box per product | **The plan** — 242 planets, 41 characters and the customs tax, then one section per chain, starting with `P0 → P1`: one row per P1, each on a planet type whose ground holds its raw material |
| ![Where to build: a start system, a jump range and the planets found](24.png) | ![The planets named under each row of the plan](25.png) |
| **Where to build** — a start system, a jump range and *High-sec only*: here 28 colonies find a planet at most 1 jump from Dodixie | **A planet for every colony** — its type, radius, security and distance under each row, with *Copy JSON* and *Open in Build* for that very planet |
| ![A Planner row with a pasted colony, and one using a library colony](23.png) | ![Buying every P2 and one P3, with the To buy list](20.png) |
| **A row's own template** — *Paste JSON…* opens a box under the Broadcast Node row and reads the colony as it lands; the row under it already counts a colony from the library | **Buying instead of building** — every P2 and the Neocoms bought: 11 factory planets instead of 242, P0 and P1 read *Not needed*, and *To buy* lists what to haul |
| ![A Planner planet opened on Build](21.png) | ![A P2→P3 Robotics colony on four launch pads](22.png) |
| **Open in Build** — the very colony the plan counted, on the planet, *Output per hour* under the Command Center | **4 pads setup** — a `P2 → P3` Robotics colony on four launch pads, each routed to every factory |
| ![Storage suggestion on a Nano-Factory colony](13.png) | ![Hovering a factory: its routes and details](14.png) |
| **Storage suggestion** — a P1→P4 colony that lasts 79.7h of the 168h asked, and the button that fixes it: two storage facilities, 175.4h | **Hover** — the rest of the colony fades, routes light up, details dock in the corner |
| ![A mixed Nano-Factory colony picked from Ways to build this](11.png) | ![Bacteria extraction with manual counts](8.png) |
| **Ways to build this, applied** — Nano-Factory making its own Ukomi Super Conductors | **P0→P1 extraction** — manual counts, storage buffer, the supply notice and the factory timer |
| ![Ways to build this table](12.png) | ![Assign P2 per factory](15.png) |
| **Ways to build this** — every variant, costed side by side | **Assign P2 per factory** — one P2 per Advanced Industry Facility |
| ![Proximity Scout filtered by planet type](3.png) | ![The same colony laid out as the letters PI](16.png) |
| **Proximity Scout** — offline, filtered by planet type | **Shape** — the same 23 factories, re-laid as the letters *PI* |
| ![A pasted colony with an overloaded link, and the Repair for EVE button](17.png) | ![The Library, one card per saved colony](9.png) |
| **Repair for EVE** — a pasted P3→P4 colony whose first link carries all seven factories: the planet says so, the panel prices the upgrade, the button writes it | **Library** — your saved colonies as cards |

More in the repository root: the empty Build screen (`1.png`), the JSON workspace (`10.png`), the Scout unfiltered and by extracted P1 (`4.png`, `5.png`), Settings (`6.png`) and About (`7.png`).

## How colonies are sized

PI has no single correct layout, so the generator does not try to invent one. It
starts from the numbers you control and builds the colony those imply:

- **Extractor yield** (default 2000 units per head per hour). Factory counts are
  derived from this rather than from spare CPU: a Basic Industry Facility
  consumes 6000 units an hour, so a 10-head extractor feeds three of them. Real
  yield depends on deposit richness and program length and decays over a cycle,
  so this is a planning assumption, not a game constant.
- **Collection interval** (6 / 12 / 24 / 48 / 72 / 168 hours). Launch pads hold
  10,000 m³ each and must cover both the inputs waiting to be consumed and the
  outputs piling up. On extraction chains the generator sizes the launch pads
  for the interval. Factory colonies (`P1→P2`, `P2→P3`,
  `P3→P4`) are built to what the Command Center fits and are never cut down to
  meet it: when their storage falls short, the planet says by how much and the
  storage suggestion offers the trade, so the choice stays yours. If a colony
  already lasts, the panel says "already covered".
- **Planet radius**. Link CPU and power scale with link length, and structures
  sit at fixed angles, so the same layout on a bigger planet costs more. This is
  why the Proximity Scout carries the radius across with the planet type.
- **Output per hour** (optional). A factory colony holds the most the Command
  Center fits unless you ask for a rate; then it holds the whole production
  sets that rate takes, one top-tier factory with its feeders per set, still
  stopped by the Command Center. A `P1→P3` Camera Drones colony at 9/h is three
  sets: 15 factories, and 240/h of each P1 to haul in. Left to itself, `P1→P3`
  gives up a launch pad when that seats one more set; a lower rate brings the pad
  back, and with it the time between trips.
- **4 pads setup** (optional, on `P1→P2`, `P2→P3` and `P3→P4`). The colony is
  generated on four launch pads, and shortcut links let every pad reach every
  factory within EVE's 7-structure route limit and the budget. When that does
  not fit, the usual pads are built and the panel says so.

Whatever decided the count, the colony is checked once it is laid out, with
every link priced at its real length. A candidate that would go over the Command
Center's CPU or power gives up structures until the laid-out colony fits. A count
you typed yourself is the exception: it is built as asked, and the panel says
what it costs.

## Storage facilities

A storage facility only lengthens a trip for goods that pass through it, and
**EVE does not route imports into storage**. Every storage facility the tool
adds is linked and routed to the factories it can feed, but on each visit you
move the inputs into it yourself, with an Expedited Transfer from a launch pad.
The tool says this wherever it offers storage.

How long a colony lasts is measured the way EVE fills it, not as one pool. A
launch pad or storage facility only holds what a route loads into it or unloads
from it, and nothing passes between linked structures on its own. Inputs and
outputs are counted apart: the structures that can feed the same factory form
one reserve for its inputs, the ones it unloads into form one for its output,
and the colony lasts until the first reserve runs dry or fills up. Four pads that
share the inputs are not 40,000 m³ of room for the product when each factory
unloads onto its own pad.

When a colony is too short for its trip, the suggestion is the smallest change
that reaches the interval, in this order:

1. **Add storage** — the fewest storage facilities that reach it, or the most
   that fit if none do.
2. **Trade production for storage** — when not even one storage facility fits
   the CPU and power budget, remove the fewest production sets that make room,
   and show what share of the output survives.
3. **Build from the tier above** — when there is nothing to trade, the same
   product from the next tier up (for example P2→P3 instead of P1→P3), with how
   its output compares.

Every suggestion is measured on the colony with all its launch pads and storage
routed to the factories they can feed, so the hours on the button are the hours
the colony you get will last. When that routing alone buys hours and nothing
else fits, it is offered by itself: *"Route storage to the factories — lasts
Nh"*.

## Route priority

EVE drains a factory's input routes in the order they were created, not evenly:
a factory with two sources empties the first completely before touching the
second. Every factory is therefore routed from its **own** launch pad first. On
a multi-pad colony that is the difference between the pads emptying together and
one pad emptying while the rest sit full.

## Colony shapes

The generator lays a colony out in rows, because rows are cheap and they fit.
They are not the only thing EVE accepts: a hand-drawn heart imported without
complaint, so positions and links are free-form as far as the game is concerned.

**Shape** in the layout panel re-lays the colony the generator just built. The
same structures move onto the cells of the shape, the links are rebuilt as a
spanning tree, every route is re-walked along that tree, and each destination's
routes are re-ordered nearest-pad-first so route priority survives the move.

| Shape | Needs at least |
|---|---|
| Standard | — (the engine's own rows) |
| Grid | 4 structures |
| Plus `+`, Diamond | 5 |
| Spiral | 6 |
| Star | 7 |
| Ring | 8 |
| `#` Hashtag | 12 |
| PI letters | 22 |

A shape is taken **only if it adds no fault** to the standard colony: no
crowding, no CPU or power overrun, no link pushed past its capacity, and enough
structures for the shape to still read as one. The dropdown therefore lists only
the shapes the colony on screen can take, and if one is refused after the fact
the panel says why in a note instead of quietly leaving the rows in place. With
**4 pads setup** ticked the shapes are judged on the four-pad colony, and a shape
that cannot carry the four pads gives way to Standard with a note: the pads are
the bigger decision.

Cost, measured across every chain, product and planet type: a link is priced by
its length alone and a tree always has one link fewer than it has structures, so
the tight shapes are free (median +0 to +11 CPU). Ring pays about +93 for its
spokes, Spiral +25 and it is the one that saturates links on bulky chains, PI
letters +17 for its bridge.

**Standard is not a shape.** It returns the generator's output byte for byte,
which is what keeps this tool and the web version building identical colonies.

## What EVE will not import

Three limits are the game's, not the tool's, and all three were measured in game
rather than read from a wiki:

- **A route passes through at most 7 structures.** On import, EVE builds every
  route that fits and drops the rest with *"Some template routes failed to
  build"*. The panel names the longest offender in red. This is also why the
  generator caps an arm at 4 factories: the fifth would put the route over 7,
  and asking for more says so instead of building something the game will
  partly ignore.
- **A link carries 1,250 m³/h at level 0**, and each level doubles it. When a
  colony pushes more than that through one link, the panel says which link, the
  level to upgrade it to in game, and what the upgrade costs — `+CPU, +MW` from
  the SDE's own load modifiers (1.4 for CPU, 1.2 for power), verified against
  in-game readouts to level 2 and marked *(estimate)* above it. A template can
  also carry a link's level itself, and an imported colony arrives with that
  link already upgraded.
- **Structures may not touch.** EVE refuses a template whose structures sit
  closer than the minimum spacing, so every colony the generator builds — and
  every shape it re-lays — is checked against it. Dragging a building by hand is
  the one place crowding is allowed: it is shown with a red ring and left to you.

The same checks run on any template, not only on the ones generated here — a
colony pasted from a forum post included — along with a fourth: whether the
Command Center level written in it supplies the CPU and power it needs.
**Repair for EVE** fixes the first two without touching a structure. A long
route is moved to load or unload at the nearest launch pad or storage, or
dropped when that shorter route already exists; a saturated link gets its level
written into the template. Spacing and budget are left to you, because fixing
them means moving or removing structures. A route that runs between two
production structures has no pad or storage end to move, and the panel says so
rather than letting the button look like it forgot one.

## Ways to build a P3 or P4

EVE has one schematic per product, so a "different recipe" can only mean a
different colony for the same output: which of the product's inputs the planet
makes, and which arrive by hauler. A P3's P2 input is made here or hauled in. A
P4's P3 input has a third choice — built here from hauled P2s — and a P4's P1
input is always hauled, since making it would mean extractors. Data Chips has
four ways; Broadcast Node has twenty-seven.

The chain selector builds the two extremes. **Ways to build this** builds every
one, each with its own budget search — a colony that makes one P2 instead of two
spends the freed CPU on more product factories — and prices them side by side.
A row that does not fit is shown in red with the reason, never hidden. The two
extremes are generated by the same code as their chains, so picking one gives
exactly the colony the chain would have, and sets that chain. A row no chain can
build reads *Mixed* in the chain selector, and the whole Build panel — budget
bars, Bill of Materials — describes the row on the planet.

The column worth reading is **m³ / unit**. A P1 is bulkier per P3 than the P2 it
becomes — 80 units at 0.19 m³ make 5 at 0.75 m³ — so every input made on the
planet adds bulk to each unit shipped out, and takes factories from the product.
On Data Chips at CC5: 5.0 m³ per unit importing both P2s, 12.6 making one, 20.3
making both. What the deeper colony buys is a supply chain of P1s alone, which
extraction planets already produce.

## Planning with the Planner

The Planner answers the question a PI spreadsheet answers: to make this much of
these products every hour, how many planets do I need, of which types, and what
goes on each one?

Demand walks down a tier at a time, P4 to P1, because a colony only imports lower
tiers. What a planet imports becomes demand for planets of its own, unless you buy
it. With P2 and P3 on the same planet as the P4, the P3s a P1→P4 planet cannot make
itself come from P1→P3 planets, and the plan lists them.

*Build or buy* has a line per tier. *Buy* takes the tier's planets out of the plan,
and the ones that only fed them: buy the P2s and nothing needs P1 or P0 any more.
Buying the P0 instead puts the P1s on factory planets with no extractor. No planet
goes straight from P0 to P3 or P4, so P1 or P2 always has separate planets; when a
choice moves another tier for that reason, the panel says so. The yield per head
sits on the P0 line, because it only counts when something is extracted.

The plan is laid out **one section per chain**, from the ground up — with every tier
on separate planets that is `P0 → P1`, `P1 → P2`, `P2 → P3`, then `P3 → P4`. Each row is one kind of planet, and each section ends on its total. The chain of a
section is also the rule for its templates: a row in the `P3 → P4` section
accepts only colonies that run `P3 → P4`, never a `P1 → P4` that happens to make
the same product. Pick a library colony or paste one, and the row counts that
colony exactly as it is — its own output per planet, its own planet type — while
*Auto-generated* gives the row back to the generator.

Tick **Find planets near a start system** under *Where to build* and every colony of
the plan also gets a real planet: the nearest one of a type that can hold it, within
the jumps you allow, *High-sec only* if you want. Each is listed under its row with
its type, radius, security and distance, and its *Copy JSON* and *Open in Build* use
that type and that radius. Extraction colonies spread over different planets before
they share one, factories share freely, and a planet never takes more colonies than
the plan has characters. When the area is too small, the panel says how many jumps
would be enough. It reads the same offline snapshot as the Scout.

| For 3 Broadcast Node + 3 Integrity Response Drones + 6 Self-Harmonizing Power Core per hour | Planets | Extraction planets | Characters at 6 each | Bought, m³ per day |
|---|---|---|---|---|
| P2 and P3 on the same planet as the P4 | 242 | 218 | 41 | — |
| P1 on the same planet as the P2, P3 as the P4 | 190 | 180 | 32 | — |
| Every tier on separate planets | 252 | 216 | 42 | — |
| P2 bought, P3 on separate planets | 12 | 0 | 2 | 29,160 |
| P3 bought | 3 | 0 | 1 | 15,552 |

At Command Center level 5 and 2000 units per head per hour. Customs tax is
charged on the game's fixed value per unit — P0 5, P1 400, P2 7,200, P3 60,000 and
P4 1,200,000 ISK — at your rate, with imports at half, so the P2s and P3s hauled
between your own planets are taxed too.

## Requirements

- Python 3.10+
- Pillow, pystray, certifi (`pip install -r requirements.txt`)
- Tkinter (ships with Python on Windows)

## Running from Source

```
pip install -r requirements.txt
python PI.py
```

## Compiled Executable

```
python -m PyInstaller build.spec
```

The result is **self-contained**. Planet artwork, the planet icons, the
structure glyphs and the offline Scout snapshot travel inside the executable and are read from the
PyInstaller bundle at runtime, so the .exe can be moved anywhere on its own.

What the app *writes* — your saved templates, the work history, your settings —
lives in a `data/` folder created beside the executable, because a bundle is
extracted to a temporary directory and erased on exit.

`data/planet_radii.json` and `data/system_names.json` are deliberately **not**
bundled. They are the caches for the live-ESI fallback, and that path only opens
if the SDE snapshot is missing — which, being bundled, it never is. Shipping
them would add 8 MB to the executable for code that does not run.

## Tests

The suite is **not in this repository**: `tests/` is kept out by `.gitignore`,
so the commands below only run in the author's working copy. They are left here
as a description of how the tool is verified.

```
python -m unittest discover -s tests -t . -p "test_*.py"   # pure logic
python tests/golden.py compare                             # generator drift
python tests/build_flow_smoke.py                           # one UI smoke script
for f in tests/*_smoke.py; do python "$f"; done            # all of them, back to back
```

The suite has three halves, which is one more than a suite should have and
exactly as many as this one needs.

`unittest` covers pure logic — recipes, budgets, layouts, route limits, the
colony model's edits, the Planner's plan. It needs no display and runs in about
thirty seconds.

`tests/golden.py` holds every chain × product × planet type generated at CC5 and
compares them byte for byte. Nothing else can tell a refactor that moved nothing
from one that moved a launch pad on one planet type. `compare` exits non-zero and
names what drifted; running it with no argument **rewrites** the baseline, which
is how an intended change is blessed.

The `*_smoke.py` scripts drive the real Tk application: the rail, the
unsaved-work guard, the window fit, the map, the wheel scope, the settings, the
Planner, the 4 pads setup. Most open a real window on top of whatever you are
doing, and each starts from a sandboxed copy of your config and history
(`tests/sandbox.py`) so a test run never touches your own saved work.
Run them back to back as well as singly — a full run is slower and more
contended than any one script, and that is where timing-sensitive behaviour
shows up.

## Project Structure

```
PI/
├── PI.py                        # Application: rail, screens, panel, map
├── Eve PI.exe                   # Compiled Windows executable (built, not committed)
├── build.spec                   # PyInstaller build definition
├── future.ico                   # Window and executable icon
├── pi_config.json               # Theme, opacity, text size, last scan, layout prefs (written on first run)
├── requirements.txt             # Python dependencies
├── how_to.txt                   # Step-by-step user guide
├── scripts/
│   ├── make_planet_assets.py    # Crops/masks the planet artwork into data/planets/
│   └── make_pi_glyphs.py        # Turns the client's PI icons into the map's glyph masks
├── src/
│   ├── pi_data.py               # Commodities, recipes, structures, chains
│   ├── debug_log.py             # PI_DEBUG-gated logging
│   ├── services/
│   │   ├── template_service.py  # Colony generation + TemplateService
│   │   ├── colony_model.py      # Parse/edit model: moves, factory sets, storage hubs, routes
│   │   ├── layout_shapes.py     # Re-lays a built colony as #, star, ring, PI…, and the 4 pads setup
│   │   ├── route_limits.py      # EVE's own limits: 7 structures a route, link capacity
│   │   ├── template_doctor.py   # What EVE refuses in any template, and the repair
│   │   ├── storage_suggestion.py# How much storage reaches the interval, and what to trade for it
│   │   ├── output_target.py     # Output per hour: what a factory makes, the sets a rate takes
│   │   ├── build_output.py      # The Output per hour list on Build, and its notes
│   │   ├── planner_model.py     # The Planner: the planets a target takes, chain by chain
│   │   ├── planet_placement.py  # The Planner: a nearby planet for every colony
│   │   ├── customs_tax.py       # Customs tax on the game's fixed value per tier
│   │   ├── template_describe.py # Reads a colony back into panel settings
│   │   ├── library_cards.py     # What a library card shows about a template
│   │   ├── stage_plan.py        # What a setting change may do to a colony
│   │   ├── stage_edit.py        # Edits that keep hand-placed structures
│   │   ├── grow_to_supply.py    # Factory counts that match the ground
│   │   ├── grace.py             # How long a colony runs after the heads stop
│   │   ├── factory_runtime.py   # Cycles remaining from what is in the pads
│   │   ├── sourcing.py          # Where each input comes from
│   │   ├── mixed_p2.py          # One P2 per factory on the ordinary layout
│   │   ├── variants.py          # Every way to build a P3/P4, costed
│   │   ├── partial_factory.py   # Colonies that make some inputs, haul the rest
│   │   ├── scout_universe.py    # Offline SDE snapshot: names, jumps, planets
│   │   ├── eve_time.py          # EVE clock formatting
│   │   └── history.py           # Always-on record of what you were working on
│   └── ui/
│       ├── stage_view.py        # The open colony and everything that acts on it
│       ├── map_render.py        # The board: the colony drawn on its planet
│       ├── planner_screen.py    # The Planner screen: one section per chain
│       ├── system_suggest.py    # System name suggestions, Scout and Planner
│       ├── scout_panel.py       # The Proximity Scout panel, window or screen
│       ├── screens.py           # The rail's destinations and their order
│       ├── more_tools.py        # The MORE TOOLS window
│       ├── collect_bar.py       # The floating COLLECT EVERY bar
│       ├── factory_timer.py     # The floating drop-off / factory timer panel
│       ├── stage_notice.py      # Supply and storage notices on the planet
│       └── template_editor.py   # Dormant — Build is the only place to edit
└── data/
    ├── planet_icons/            # CCP planet renders, one per planet type  (bundled)
    ├── planets/                 # Planet artwork for the map, WebP         (bundled)
    ├── pi_icons/                # Structure glyph masks for the map        (bundled)
    ├── scout-universe.json      # SDE snapshot for the offline Scout       (bundled)
    ├── templates/               # Your own saved colonies                  (written)
    ├── history.json             # Work history, newest 60 states           (written)
    ├── system_*_planets.json    # Cached Proximity Scout scans             (written)
    ├── planet_radii.json        # Cached planet radii (ESI fallback only)
    └── system_names.json        # Cached system names (ESI fallback only)
```

## Usage Overview

See `how_to.txt` for a step-by-step walkthrough.

## Data Sources

- Systems, stargates, planets and planet radii: a snapshot of the EVE Online SDE, bundled as `data/scout-universe.json`
- Fallback only, if that snapshot is missing: systems and planets from the [EVE Swagger Interface (ESI)](https://esi.evetech.net), radii from `mapDenormalize.csv` in the [Fuzzwork SDE dump](https://www.fuzzwork.co.uk/dump/latest/csv/), cached in `data/planet_radii.json`
- Structure icons on the map: the client's Planetary Industry icons, from the [EVE University UniWiki](https://wiki.eveuniversity.org/UniWiki:Icons)
- PI recipes and resource tables: EVE Online SDE / community data
- Original template math: *Planetary_Interaction_PI_Template_Generator* by Razkin
