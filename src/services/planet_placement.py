"""Une planète nommée pour chaque colonie d'un plan, près d'un système de départ.

Portage de `WEBTOOL/src/features/planner/planet-placement.ts` et de
`use-nearby-planets.ts` (outil web, 2026-12-12), arrivé ici le 2026-12-25.
Demandé par JF : le plan s'arrête à « 3 Lava planets », et le Scout sait déjà
quelles planètes Lava sont à côté. Ceci joint les deux. Il nomme les planètes
et ne les compte jamais : `build_plan` reste la seule réponse à « combien ».

Ce qu'il ne peut pas savoir, c'est à quel point une planète est riche — le SDE
ne le dit pas — donc « la plus proche » est tout ce qu'il prétend.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import NamedTuple, Optional

from src.pi_data import PLANET_TYPES
from src.services.planner_model import (PLANNER_RADIUS_KM, _built, _locale2,
                                        builder_config_for, colony_output)
from src.services.scout_universe import (MAX_JUMPS, MIN_JUMPS, ScoutError, jump_count)
from src.services.template_service import analyze_template

# Plus de colonies que ça et personne ne lit les noms : l'équivalent de 84
# personnages.
MAX_PLACED_COLONIES = 500

_EPSILON = 1e-9
_TOO_BIG_TO_FIT = "This colony does not fit on a planet this big."
_OVER_LIMITS = ("This template goes over the command centre's limits here: "
                "the planet is too big.")


class Site(NamedTuple):
    """Une planète à portée, et où elle est."""
    planet_id: int
    name: str
    planet_type: str
    radius_km: Optional[float]
    system_id: int
    security: Optional[float]
    jumps: int


@dataclass(frozen=True)
class PlacedPlanet:
    """Une planète d'une ligne, et combien de colonies de la ligne s'y tiennent.

    `shared_by` : les colonies de tout le plan sur cette planète, chacune
    voulant son propre personnage. `warning` : pourquoi cette planète donne
    moins que ce que le plan compte, ou None.
    """
    planet: Site
    colonies: int
    shared_by: int
    warning: Optional[str]


@dataclass(frozen=True)
class RowPlacement:
    """Les planètes d'une ligne du plan.

    `missing` : ses colonies sans planète à portée. `planet_types` : les types
    où elle a été cherchée, vide quand celui de son gabarit est inconnu.
    """
    planets: tuple
    missing: int
    planet_types: tuple


@dataclass(frozen=True)
class PlanPlacement:
    """Les planètes de tout le plan, par `row_key` ; une ligne que le plan ne
    peut pas construire n'y est pas.

    `systems` : combien de systèmes les portent. `farthest` : les sauts jusqu'à
    la plus lointaine. `too_big` : plan au-delà de `MAX_PLACED_COLONIES`, rien
    n'a été nommé.
    """
    rows: dict = field(default_factory=dict)
    placed: int = 0
    missing: int = 0
    systems: int = 0
    farthest: int = 0
    too_big: bool = False


@dataclass(frozen=True)
class NearbyView:
    """Ce que le panneau « Where to build » affiche.

    `tone` : « error » pour quelque chose à corriger, « warning » pour un plan
    à court de planètes, None sinon. `placement` : None quand il n'y a rien à
    nommer.
    """
    text: str
    tone: Optional[str] = None
    placement: Optional[PlanPlacement] = None


class _Row(NamedTuple):
    """Une ligne du plan qui attend des planètes."""
    key: tuple
    stage: object
    group: object
    planet_types: tuple
    colonies: int


def row_key(stage, group):
    """La clé d'une ligne du plan : son étape et son groupe, uniques à eux deux."""
    return (stage.key, group.id)


def _types_for(stage, group, draft):
    """Les types de planète où chercher pour cette ligne.

    Existe pour séparer « Barren, parce que c'est le premier de la liste » de
    « Barren, parce que le joueur l'a choisi » : le premier cède à ce qui est
    proche, le second non. Un gabarit du joueur garde toujours son type.
    """
    if group.source != "live":
        return group.planet_types
    own = next((entry for entry in (draft.groups or {}).get(stage.product_name) or ()
                if entry.id == group.id), None)
    picked = (own.source.planet_type if own is not None and own.source.kind == "live"
              else draft.planet_choices.get(stage.key))
    return (picked,) if picked in stage.planet_types else stage.planet_types


def _rows_of(plan, draft):
    """Les lignes du plan qui ont des colonies à placer, celles que le plan
    refuse exclues.
    """
    return [_Row(row_key(stage, group), stage, group, _types_for(stage, group, draft),
                 group.planets)
            for stage in plan.stages for group in stage.groups
            if group.problem is None and group.planets > 0]


def _sites_of(scan):
    """Les planètes du parcours, la plus proche d'abord.

    À distance égale, la plus petite : ses liens coûtent moins, donc une usine
    y tient mieux. Le nom départage le reste, pour que la liste ne bouge jamais
    sans raison. Un type inconnu (planète brisée) ne porte pas de colonie.
    """
    sites = [Site(planet["planet_id"], planet["name"], planet["type"], planet["radius"],
                  system_id, system["security"], system["jump_dist"])
             for system_id, system in scan.systems.items()
             for planet in system["planets"] if planet["type"] in PLANET_TYPES]
    sites.sort(key=lambda site: (site.jumps,
                                 math.inf if site.radius_km is None else site.radius_km,
                                 site.name.casefold()))
    return sites


def builder_config_for_planet(stage, group, draft, planet):
    """Ce que Build doit recevoir pour montrer la colonie de cette planète, ou
    None pour un gabarit du joueur.

    Existe pour que « Open in Build », « Copy JSON » et l'avertissement de
    taille parlent de la même colonie : celle du vrai type et du vrai rayon,
    pas celle de 5 000 km que le plan compte.
    """
    if group.source != "live":
        return None
    return builder_config_for(
        stage.product_name, group.chain_name or stage.chain_name, planet.planet_type, draft,
        _radius_of(planet))


def _radius_of(planet):
    """Le rayon d'une planète, ou celui du plan quand le SDE ne le donne pas."""
    return PLANNER_RADIUS_KM if planet.radius_km is None else planet.radius_km


def _over_limits(analysis):
    """Vrai si la colonie demande plus que ce que le centre de commande donne."""
    return (analysis["cpu_used"] > analysis["cpu_max"]
            or analysis["power_used"] > analysis["power_max"])


def _colony_on(stage, group, draft, planet):
    """La colonie d'une ligne sur une planète précise, et ce qui y cloche :
    (gabarit ou None, avertissement ou None).

    Existe parce que le plan compte des colonies de 5 000 km et que les liens
    coûtent plus cher sur une grosse planète : une usine peut y faire moins, et
    le joueur doit le lire ici plutôt que le découvrir en jeu.
    """
    if group.source != "live":
        template = group.template
        if template is None or planet.radius_km is None:
            return template, None
        options = {"yield_per_head": draft.yield_per_head}
        here = analyze_template({**template, "Diam": planet.radius_km * 2.0}, options)
        # Un gabarit déjà hors limites chez lui ne l'est pas à cause de la planète.
        too_big = _over_limits(here) and not _over_limits(analyze_template(template, options))
        return template, _OVER_LIMITS if too_big else None
    template, analysis, _why = _built(builder_config_for_planet(stage, group, draft, planet))
    if template is None:
        return None, _TOO_BIG_TO_FIT
    makes = colony_output(analysis, stage.product_name)
    if makes < group.per_planet_per_hour - _EPSILON:
        return template, (f"Makes {_locale2(makes)}/h here, not the "
                          f"{_locale2(group.per_planet_per_hour)}/h the plan counts: "
                          "the planet is too big.")
    return template, None


def colony_for_planet(stage, group, draft, planet):
    """Le gabarit à copier pour cette planète, à son type et à sa taille, ou
    None si la colonie n'y tient pas.

    Existe à part du placement parce qu'un grand plan nomme des centaines de
    planètes et que le joueur en copie une : chaque colonie est générée au clic.
    """
    return _colony_on(stage, group, draft, planet)[0]


class _Matching:
    """Le partage des planètes entre les lignes, une colonie à la fois.

    Existe parce qu'un choix glouton se trompe : donner la seule Lava du coin à
    un produit qui se contenterait d'une Barren laisse sans planète celui qui
    n'a que Lava. Ici, une planète offerte peut faire déménager des colonies
    déjà placées pour en caser une de plus. Comme le coût d'une planète ne
    dépend que d'elle, offrir les plus proches d'abord donne à la fois le plus
    de colonies placées et les planètes les plus proches.
    """

    def __init__(self, rows, sites):
        """Personne n'est placé : chaque ligne attend toutes ses colonies."""
        self._sites = sites
        self._rows = rows
        self._held = [{} for _ in rows]
        self.missing = [row.colonies for row in rows]
        self.load = [0] * len(sites)

    def held_by(self, row):
        """Les colonies d'une ligne par planète, la plus proche d'abord."""
        return sorted(self._held[row].items())

    def _move(self, row, site, change):
        """Ajoute (1) ou retire (-1) une colonie d'une ligne sur une planète."""
        held = self._held[row]
        count = held.get(site, 0) + change
        if count:
            held[site] = count
        else:
            del held[site]

    def offer(self, start, active, accepts):
        """Essaie de placer une colonie de plus sur cette planète ; vrai si oui.

        Parcours en largeur : la planète cherche une ligne qui l'accepte ; si
        cette ligne est complète, une de ses planètes peut être cédée et cherche
        à son tour, jusqu'à trouver une ligne à qui il en manque une.
        """
        reached_from = {}
        given_by = {}
        queue = deque([start])
        seen = {start}
        while queue:
            site = queue.popleft()
            for row in active:
                if row in reached_from or not accepts(self._rows[row], self._sites[site]):
                    continue
                reached_from[row] = site
                if self.missing[row] > 0:
                    self.missing[row] -= 1
                    self.load[start] += 1
                    self._settle(row, start, reached_from, given_by)
                    return True
                for held in self._held[row]:
                    if held not in seen:
                        seen.add(held)
                        given_by[held] = row
                        queue.append(held)
        return False

    def _settle(self, row, start, reached_from, given_by):
        """Applique la chaîne de déménagements trouvée par `offer`, de la fin au
        début.
        """
        while True:
            site = reached_from[row]
            self._move(row, site, 1)
            if site == start:
                return
            row = given_by[site]
            self._move(row, site, -1)


def _right_type(row, site):
    """La règle la plus large : la planète est d'un type que la ligne accepte."""
    return site.planet_type in row.planet_types


def _match_rows(rows, sites, per_planet, prefers):
    """Place toutes les lignes : l'extraction d'abord, les usines ensuite.

    Existe pour l'ordre des préférences. L'extraction vide le sol, donc chaque
    colonie prend sa propre planète tant qu'il en reste, et le partage ne vient
    qu'après. Une usine ne prend rien au sol : elle va au plus près, quitte à
    partager. Dans les deux cas une planète où la colonie tient toutes ses
    promesses (`prefers`) passe avant une où elle en ferait moins.

    `per_planet` est le nombre de personnages du plan : un personnage n'a
    qu'une colonie par planète.
    """
    matching = _Matching(rows, sites)
    rules = [_right_type] if prefers is None else [prefers, _right_type]
    extraction = [index for index, row in enumerate(rows) if row.group.role == "extraction"]
    every_row = list(range(len(rows)))

    def waiting(active):
        """Vrai s'il reste une colonie de ces lignes à placer."""
        return any(matching.missing[row] > 0 for row in active)

    # Une planète refusée sous une règle le reste : placer d'autres colonies ne
    # libère jamais une chaîne de déménagements qui n'existait pas.
    refused = [set() for _ in rules]
    for share in range(1, per_planet + 1):
        if not waiting(extraction) or all(len(gone) == len(sites) for gone in refused):
            break
        for gone, accepts in zip(refused, rules):
            for site in range(len(sites)):
                if not waiting(extraction):
                    break
                if (matching.load[site] < share and site not in gone
                        and not matching.offer(site, extraction, accepts)):
                    gone.add(site)

    for accepts in rules:
        full = set()
        start = 0
        while start < len(sites) and waiting(every_row):
            # Les planètes d'une même distance, remplies couche par couche : la
            # moins chargée d'abord, puis on partage avant d'aller un saut plus
            # loin.
            end = start
            while end < len(sites) and sites[end].jumps == sites[start].jumps:
                end += 1
            for share in range(1, per_planet + 1):
                if len(full) >= end:
                    break
                for site in range(start, end):
                    if not waiting(every_row):
                        break
                    if (matching.load[site] < share and site not in full
                            and not matching.offer(site, every_row, accepts)):
                        full.add(site)
            start = end
    return matching


# Pour une colonie générée et un type de planète : [plus grand rayon où elle
# garde le débit compté à 5 000 km, plus petit où elle le perd]. Une fois perdu,
# il ne revient jamais sur une planète plus grosse (vérifié le 2026-12-25 sur
# 1 512 combinaisons produit, chaîne, niveau et rendement, à 22 rayons), donc
# deux bornes répondent pour toutes les planètes entre elles.
_KNOWN_FITS = {}
_MAX_KNOWN_FITS = 20_000


def _full_output(sites, draft):
    """La règle « la colonie fait, sur cette planète, ce que le plan compte ».

    Existe pour que les usines évitent les géantes sans générer une colonie par
    planète de la région : la plus grosse planète de chaque type est essayée
    d'abord, et si la colonie y tient, elle tient sur toutes. Sinon chaque
    planète essayée resserre les bornes, et une dizaine de colonies suffisent.
    """
    biggest = {}
    for site in sites:
        biggest[site.planet_type] = max(_radius_of(site), biggest.get(site.planet_type, 0))
    # Une colonie générée ne dépend que de ces réglages : la réponse est gardée
    # d'une frappe à l'autre, car changer un débit ne change aucune colonie. Un
    # gabarit du joueur peut être n'importe quoi, alors le sien ne sert qu'ici.
    own_fits = {}

    def fits(row, site):
        """Vrai si la colonie de la ligne garde son débit sur cette planète."""
        live = row.group.source == "live"
        known = _KNOWN_FITS if live else own_fits
        key = (row.stage.key if live else row.key, site.planet_type,
               draft.command_center_level, draft.yield_per_head)
        bounds = known.get(key)
        if bounds is None:
            if len(known) >= _MAX_KNOWN_FITS:
                known.clear()
            bounds = known[key] = [-1, math.inf]
        radius = _radius_of(site)
        for tried in (biggest[site.planet_type], radius):
            if radius <= bounds[0]:
                return True
            if radius >= bounds[1]:
                return False
            if bounds[0] < tried < bounds[1]:
                here = _colony_on(row.stage, row.group, draft, site._replace(radius_km=tried))
                if here[1] is None:
                    bounds[0] = tried
                else:
                    bounds[1] = tried
        return radius <= bounds[0]

    return lambda row, site: _right_type(row, site) and fits(row, site)


def place_plan(plan, draft, scan):
    """Une planète nommée pour chaque colonie du plan, dans ce que le parcours
    a trouvé.

    Existe pour répondre à « lesquelles ? » après « combien ? ». Ce qui ne
    trouve pas de planète est compté et dit, jamais oublié. Miroir de
    `placePlan`.
    """
    if plan.total_planets > MAX_PLACED_COLONIES:
        return PlanPlacement(too_big=True)
    rows = _rows_of(plan, draft)
    sites = _sites_of(scan)
    makes_full = _full_output(sites, draft)
    matching = _match_rows(rows, sites, plan.characters, makes_full)

    placements = {}
    used = set()
    for index, row in enumerate(rows):
        planets = []
        for site_index, colonies in matching.held_by(index):
            site = sites[site_index]
            used.add(site_index)
            planets.append(PlacedPlanet(
                site, colonies, matching.load[site_index],
                None if makes_full(row, site)
                else _colony_on(row.stage, row.group, draft, site)[1]))
        placements[row.key] = RowPlacement(tuple(planets), matching.missing[index],
                                           row.planet_types)
    missing = sum(matching.missing)
    return PlanPlacement(rows=placements,
                         placed=sum(row.colonies for row in rows) - missing,
                         missing=missing,
                         systems=len({sites[site].system_id for site in used}),
                         farthest=max((sites[site].jumps for site in used), default=0))


def jumps_needed(plan, draft, beyond, scan_at):
    """Le plus petit nombre de sauts, au-delà de `beyond`, qui place tout le
    plan, ou None.

    Existe pour que « il en manque deux » dise aussi quoi faire : la distance
    est essayée pour vrai, jamais devinée. Une ligne au type de planète inconnu
    est laissée de côté, puisqu'aucune distance ne l'aiderait.
    """
    rows = [row for row in _rows_of(plan, draft) if row.planet_types]
    for jumps in range(beyond + 1, MAX_JUMPS + 1):
        matching = _match_rows(rows, _sites_of(scan_at(jumps)), plan.characters, None)
        if not any(matching.missing):
            return jumps
    return None


def jumps_problem(jumps):
    """Pourquoi ce nombre de sauts ne peut pas être cherché, ou None. `jumps`
    est NaN quand la case ne contient pas un nombre. Miroir de `jumpsProblem`.
    """
    if not math.isfinite(jumps) or jumps != int(jumps):
        return f"Invalid jump count. Enter a whole number from {MIN_JUMPS} to {MAX_JUMPS}."
    if not MIN_JUMPS <= jumps <= MAX_JUMPS:
        return f"Invalid jump count. {int(jumps)} is outside {MIN_JUMPS} to {MAX_JUMPS}."
    return None


def nearby_planets(universe, draft, plan):
    """Ce que le panneau affiche pour un plan, un départ et un univers ouvert.

    Existe pour que chaque raison de ne rien nommer ait sa phrase : case vide,
    système inconnu, départ hors high-sec, plan vide ou trop gros. Quand il
    manque des planètes, la distance qui suffirait est cherchée pour vrai.
    Miroir de `nearbyPlanets`.
    """
    near = draft.nearby
    issue = jumps_problem(near.jumps)
    if issue is not None:
        return NearbyView(issue, "error")
    jumps = int(near.jumps)

    def scan_at(distance):
        """Le parcours du départ choisi, à cette distance."""
        return universe.walk(near.system_name, distance, near.high_sec_only)

    try:
        scan = scan_at(jumps)
    except ScoutError as failure:
        return NearbyView(str(failure), "error")
    if not plan.stages:
        return NearbyView("Choose a product above to find its planets.")

    placement = place_plan(plan, draft, scan)
    if placement.too_big:
        return NearbyView(f"This plan takes {plan.total_planets:,} planets. Planets are only "
                          f"named for plans of up to {MAX_PLACED_COLONIES}.", "warning")
    total = placement.placed + placement.missing
    if total == 0:
        return NearbyView("No colony of this plan can be built yet, so there is nothing "
                          "to place.")
    start = scan.origin_name
    colonies = f"{total} colon{'y' if total == 1 else 'ies'}"
    if placement.missing == 0:
        where = (f", all in {start}." if placement.farthest == 0
                 else f" in {placement.systems} system{'' if placement.systems == 1 else 's'}, "
                      f"at most {jump_count(placement.farthest)} from {start}.")
        return NearbyView(f"{colonies} placed{where}", None, placement)

    text = (f"{placement.missing} of {colonies} {'has' if placement.missing == 1 else 'have'} "
            f"no planet within {jump_count(jumps)} of {start}.")
    # Un gabarit au type inconnu ne trouvera rien plus loin : pas de conseil.
    if any(row.missing > 0 and row.planet_types for row in placement.rows.values()):
        if not universe.has_gates(scan.origin_id):
            text += f" {start} has no stargates, so only its own planets count."
        elif jumps < MAX_JUMPS:
            enough = jumps_needed(plan, draft, jumps, scan_at)
            text += (f" Even {jump_count(MAX_JUMPS)}"
                     f"{' in high-sec' if near.high_sec_only else ''} would not be enough."
                     if enough is None else f" {jump_count(enough)} would be enough.")
    return NearbyView(text, "warning", placement)


def missing_text(row, jumps):
    """Pourquoi des colonies d'une ligne restent sans planète.

    Existe pour nommer les types qui manquent : c'est ce que le joueur peut
    changer, en choisissant un autre type, un autre départ ou plus de sauts.
    """
    without = f"{row.missing} without a planet"
    if not row.planet_types:
        return f"{without}: this template's planet type is unknown."
    *others, last = row.planet_types
    types = f"{', '.join(others)} or {last}" if others else last
    return f"{without}: no free {types} within {jump_count(jumps)}."
