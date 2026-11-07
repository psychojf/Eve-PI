"""Le Planner : ce qu'un ensemble de produits à un débit demande, planète par
planète, avec le gabarit de chacune.

Portage de `WEBTOOL/src/features/planner/planner-model.ts` (2026-11-06),
demandé par un contact de JF qui tient tout son empire PI dans un tableur :
*« enter what you want to produce and how (Extraction -> P1, P1 -> P4, for
example), and it immediately shows you the number of planets needed and the
corresponding template for each planet »*.

Chaque planète ici est une colonie que le générateur de Build pose vraiment —
la même config que le panneau de Build envoie à `TemplateService.generate` —
si bien qu'un compte n'est jamais l'estimation d'une autre colonie, et
« Open in Build » montre exactement la planète comptée. Aucun prix et aucun
réseau : ce que vaut un plan est une question pour plus tard (choix de JF :
*« no cost looking or esi calls please »*).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Optional

from src.pi_data import (CHAINS, COMMODITIES, DEFAULT_COLLECTION_HOURS,
                         DEFAULT_YIELD_PER_HEAD, HTIF_PLANET_TYPES, NAME_TO_TIER,
                         PLANET_RESOURCES, PLANET_TYPES)
from src.services.template_service import TemplateService, analyze_template, find_recipe

_TIER_ORDER = ("P0", "P1", "P2", "P3", "P4")
_PLANNED_TIERS = ("P4", "P3", "P2", "P1")
_EPSILON = 1e-9

# Le rayon de la planète de chaque colonie du plan : celui que Build prend par
# défaut (`DEFAULT_PLANET_RADIUS_KM` de l'outil web), et ce que l'écran annonce.
PLANNER_RADIUS_KM = 5000

# La forme standard, écrite en clair : `layout_shapes` importe template_service
# et ce module n'a besoin que du nom.
_STANDARD = "standard"


@dataclass(frozen=True)
class PlanTarget:
    """Une chose que le joueur veut du plan, à un débit.

    `product_name` None tant qu'aucun produit n'est choisi : une telle ligne ne
    planifie rien.
    """
    product_name: Optional[str]
    per_hour: float


@dataclass(frozen=True)
class PlannerDraft:
    """Tout ce que l'écran Planner règle.

    `via` : les niveaux où les marchandises s'arrêtent entre le sol et le
    produit le plus avancé — ("P1",) est *Extraction → P1 → P4*, la route du
    tableur. Gardé tel que demandé même quand il ne va plus aux produits, pour
    qu'un P4 retiré puis remis retrouve sa route ; `route_for_draft` le relit
    contre les produits du moment. `planet_choices` : le type de planète choisi
    pour une étape, par `stage_key`.
    """
    targets: tuple = ()
    via: tuple = ("P1",)
    command_center_level: int = 5
    yield_per_head: float = DEFAULT_YIELD_PER_HEAD
    tax_rate_percent: float = 10
    planets_per_character: int = 6
    planet_choices: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PlanRoute:
    """Une façon d'aller du sol au produit le plus avancé.

    `id` : les niveaux de `via` joints par « + », vide quand le sol y mène
    directement. `chains` : la chaîne de chaque pas, dans l'ordre où voyagent
    les marchandises.
    """
    id: str
    via: tuple
    label: str
    chains: tuple


@dataclass(frozen=True)
class PlanStage:
    """Une sorte de planète du plan : une colonie, et combien il en faut.

    `per_planet_per_hour` : ce qu'une planète fait du produit. `demand_per_hour`
    : ce que le plan en demande. `planets_exact` : le rapport des deux, la
    colonne « planets needed » du tableur ; `planets` : les planètes entières à
    bâtir. `imports_per_hour` / `surplus_per_hour` : ce que toutes les planètes
    de l'étape font entrer, et ce qu'elles font en plus que rien n'utilise.
    `note` : ce que le plan a décidé à la place du joueur, dit tout haut.
    `problem` : pourquoi la colonie ne peut pas se bâtir ; ses planètes ne
    comptent pas.
    """
    key: str
    chain_name: str
    product_name: str
    tier: str
    role: str
    planet_types: tuple
    planet_type: Optional[str]
    template: Optional[dict]
    per_planet_per_hour: float
    demand_per_hour: float
    planets_exact: float
    planets: int
    imports_per_hour: dict
    surplus_per_hour: dict
    note: Optional[str]
    problem: Optional[str]


@dataclass(frozen=True)
class PlanResult:
    """Le plan entier : ses étapes (niveau le plus haut d'abord, usines avant
    extractions à niveau égal), ses comptes, ce qui passe par un bureau de
    douane, et pourquoi il est incomplet — vide quand chaque planète se bâtit.
    """
    route: Optional[PlanRoute]
    stages: tuple
    total_planets: int
    extraction_planets: int
    factory_planets: int
    characters: int
    exports: dict
    imports: dict
    problems: tuple


def _rank(tier):
    """La position d'un niveau, de P0 à P4.

    Existe parce que toute la planification compare des niveaux : une route
    monte, et une colonie n'importe jamais que des produits d'un niveau plus bas.
    """
    return _TIER_ORDER.index(tier)


def _chain_between(source, target):
    """La chaîne de Build qui passe d'un niveau à l'autre, ou None.

    Existe pour que les routes du Planner soient faites des chaînes que le
    générateur connaît vraiment, lues dans le catalogue plutôt que recopiées.
    """
    for name, chain in CHAINS.items():
        if chain["source_tier"] == source and chain["target_tier"] == target:
            return name
    return None


def _paths_to(top):
    """Tous les chemins du sol jusqu'à ce niveau, une chaîne existante à chaque pas.

    Existe parce que la question « comment » de la demande a autant de réponses
    que de façons d'enchaîner les chaînes, et qu'aucune ne doit être proposée si
    le générateur ne sait pas la construire.
    """
    paths = []

    def walk(path):
        """Prolonge le chemin d'un pas, partout où une chaîne mène."""
        last = path[-1]
        if last == top:
            paths.append(path)
            return
        for nxt in _TIER_ORDER:
            if (_rank(last) < _rank(nxt) <= _rank(top)
                    and _chain_between(last, nxt) is not None):
                walk(path + [nxt])

    walk(["P0"])
    return paths


def plan_routes(top):
    """Les routes offertes pour ce niveau, celle du tableur d'abord.

    Existe pour remplir la liste « How » : celle qui extrait du P1 en premier
    (le cas du tableur), puis les autres de la plus courte à la plus longue,
    dans un ordre qui ne bouge jamais.
    """
    routes = []
    for path in _paths_to(top):
        via = tuple(path[1:-1])
        chains = []
        for index in range(1, len(path)):
            chain = _chain_between(path[index - 1], path[index])
            if chain is not None:
                chains.append(chain)
        routes.append(PlanRoute(id="+".join(via), via=via,
                                label=" → ".join(["Extraction", *path[1:]]),
                                chains=tuple(chains)))
    return tuple(sorted(routes, key=lambda route: (0 if route.id == "P1" else 1,
                                                   len(route.via), route.id)))


def _planned_tier(product_name):
    """Le niveau d'un produit que le Planner sait planifier, ou None.

    Existe pour écarter d'un seul geste une ligne sans produit et un nom que le
    catalogue ne connaît pas : P0 ne se planifie pas, il se trouve au sol.
    """
    if product_name is None:
        return None
    tier = NAME_TO_TIER.get(product_name)
    return None if tier is None or tier == "P0" else tier


def _top_tier(targets):
    """Le niveau le plus avancé parmi les produits demandés, ou None.

    Existe parce que c'est lui qui décide des routes offertes : une route mène
    du sol au produit le plus avancé, et les autres produits s'y raccrochent.
    """
    top = None
    for target in targets:
        tier = _planned_tier(target.product_name)
        if tier is not None and (top is None or _rank(tier) > _rank(top)):
            top = tier
    return top


def route_choices(draft):
    """Les routes que la liste « How » offre pour ces produits ; aucune tant
    qu'aucun produit n'est choisi.

    Existe pour que l'écran et le plan lisent les mêmes routes au même sommet.
    """
    top = _top_tier(draft.targets)
    return () if top is None else plan_routes(top)


def route_for_draft(draft):
    """La route que le plan suit pour ces produits.

    Existe parce que la route choisie peut ne plus convenir quand les produits
    changent : elle est gardée si elle va encore, raccourcie aux niveaux sous le
    nouveau sommet si cela suffit, et sinon la route par défaut est prise — que
    la liste affiche, donc rien ne change sans se voir.
    """
    top = _top_tier(draft.targets)
    if top is None:
        return None
    routes = plan_routes(top)
    asked = "+".join(draft.via)
    below = "+".join(tier for tier in draft.via if _rank(tier) < _rank(top))
    for wanted in (asked, below):
        for route in routes:
            if route.id == wanted:
                return route
    return routes[0] if routes else None


def stage_key(chain_name, product_name):
    """La clé d'une étape du plan : sa chaîne et son produit.

    Existe pour retenir le type de planète choisi pour une étape ; une étape ne
    change jamais de candidates tant que sa chaîne et son produit sont les mêmes.
    """
    return f"{chain_name}|{product_name}"


def _is_number(value):
    """Un nombre fini, booléens exclus."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def target_problem(target):
    """Pourquoi une ligne ne peut pas être planifiée, ou None.

    Existe pour que l'écran affiche l'alerte sous la case, et que le plan
    écarte la même ligne pour la même raison : une case refusée ne doit jamais
    ne rien faire en silence.
    """
    if _is_number(target.per_hour) and target.per_hour > 0:
        return None
    return "Units per hour must be above 0."


def yield_problem(yield_per_head):
    """Pourquoi ce rendement par tête ne peut pas servir, ou None.

    Existe parce qu'un rendement nul donnerait une infinité de planètes
    d'extraction : le plan est refusé avec la raison plutôt que de l'afficher.
    """
    if _is_number(yield_per_head) and yield_per_head > 0:
        return None
    return "Yield per head must be above 0."


def tax_rate_problem(rate_percent):
    """Pourquoi ce taux de taxe ne peut pas servir, ou None.

    Existe parce qu'un bureau de douane prend entre 0 et 100 % : hors de là, la
    taxe affichée serait fausse, alors l'écran le dit au lieu de la calculer.
    """
    if _is_number(rate_percent) and 0 <= rate_percent <= 100:
        return None
    return "Tax rate must be between 0 and 100%."


def create_default_planner_draft():
    """Le brouillon d'un Planner neuf : une ligne sans produit, la route du
    tableur, un command center 5 et le rendement par défaut de Build.

    Existe pour qu'il n'y ait qu'une définition de « rien encore » : l'écran,
    l'application et les tests partent tous d'ici.
    """
    return PlannerDraft(targets=(PlanTarget(None, 1),))


def plannable_products():
    """Les produits qu'une ligne peut demander, par niveau, en ordre alphabétique.

    Existe pour remplir la liste de la ligne : tout ce qui se fabrique, de P1 à
    P4, regroupé comme le joueur les range. Liste de (niveau, noms).
    """
    return tuple((tier, tuple(sorted(COMMODITIES[tier])))
                 for tier in ("P1", "P2", "P3", "P4"))


def _ground_resources(product_name):
    """Les ressources P0 dont un produit est fait, dans l'ordre de ses recettes.

    Existe parce qu'une planète d'extraction doit toutes les avoir dans son
    sol : un P2 extrait sur place demande les deux.
    """
    if NAME_TO_TIER.get(product_name) == "P0":
        return [product_name]
    resources = []
    recipe = find_recipe(product_name) or {}
    for input_name, _quantity in recipe.get("input", ()):
        for resource in _ground_resources(input_name):
            if resource not in resources:
                resources.append(resource)
    return resources


def _planet_types_for(chain_name, product_name):
    """Les types de planète où cette colonie peut se construire.

    Existe parce que trois règles du jeu décident : une extraction veut ses
    ressources dans le sol, une usine haute technologie n'existe que sur Barren
    et Temperate, et les autres usines vont partout.
    """
    chain = CHAINS[chain_name]
    if chain.get("extracts"):
        resources = _ground_resources(product_name)
        return tuple(planet for planet in PLANET_TYPES
                     if all(resource in PLANET_RESOURCES.get(planet, ())
                            for resource in resources))
    if chain["facility"] == "High-Tech Industry Facility":
        return tuple(planet for planet in PLANET_TYPES if planet in HTIF_PLANET_TYPES)
    return tuple(PLANET_TYPES)


def builder_config_for(product_name, chain_name, planet_type, draft):
    """La config complète du panneau de Build qui construit la colonie d'une étape.

    Existe pour que le Planner et Build ne puissent pas diverger : le plan
    compte la colonie de cette config, et « Open in Build » pose ce même
    panneau. Complète plutôt qu'un correctif de quelques champs, pour qu'un
    réglage laissé dans Build (compteurs manuels, forme, stockage, débit) ne
    change pas la colonie ouverte. Miroir de `builderDraftFor`.
    """
    return {
        "product_name": product_name,
        "chain_name": chain_name,
        "planet_type": planet_type,
        "cc_level": draft.command_center_level,
        "planet_diameter": PLANNER_RADIUS_KM * 2.0,
        "use_sf": False,
        "layout": {"yield_per_head": draft.yield_per_head,
                   "collection_hours": DEFAULT_COLLECTION_HOURS,
                   "use_sf": False, "shape": _STANDARD},
    }


def builder_config_for_stage(stage, draft):
    """Ce que Build doit recevoir pour montrer la planète de cette étape.

    Existe pour le bouton « Open in Build » : la config entière, pour que la
    colonie à l'écran soit celle que le plan a comptée.
    """
    return builder_config_for(stage.product_name, stage.chain_name,
                              stage.planet_type, draft)


def _supplier_for(product_name, tier, path):
    """La chaîne qui fabrique ce produit dans cette route, et ce qu'il faut
    dire si la route a dû céder.

    Existe pour appliquer une seule règle à tous les produits du plan : chaque
    produit vient du niveau de la route juste en dessous de lui. Un P3 importé
    par une planète P1 → P4 sur *Extraction → P1 → P4* vient donc de P1 → P3.
    Seule exception : un P2 qu'aucune planète ne peut extraire seule est
    fabriqué à partir de P1, et l'étape le dit.
    """
    source = "P0"
    for step in path:
        if _rank(source) < _rank(step) < _rank(tier):
            source = step
    chain_name = _chain_between(source, tier)
    if (chain_name == "P0 → P2 (Extraction)"
            and not _planet_types_for(chain_name, product_name)):
        resources = _ground_resources(product_name)
        return (_chain_between("P1", "P2"),
                f"No planet type holds both {' and '.join(resources)}, so this P2 is "
                "made from P1 on a factory planet instead.")
    return chain_name, None


# Les colonies déjà bâties, par config : une colonie ne dépend que de sa config,
# et l'écran redemande le même plan à chaque frappe. Borné, pour qu'une longue
# session de réglages ne garde pas tout.
_BUILT_CACHE = {}
_BUILT_CACHE_MAX = 512


def _built(config):
    """La colonie de cette config et son analyse, ou (None, raison).

    Existe pour que chaque étape soit la colonie que `TemplateService.generate`
    rend pour la config de Build, et pour ne la bâtir qu'une fois : le plan se
    refait à chaque frappe de l'écran. L'analyse prend le rendement et
    l'intervalle du panneau, comme celle de Build.
    """
    key = repr(sorted((k, repr(v)) for k, v in config.items()))
    hit = _BUILT_CACHE.get(key)
    if hit is not None:
        return hit
    service = TemplateService()
    template = service.generate(config)
    if template is None:
        result = (None, None, service.why_not(config)
                  or f"The {config['chain_name']} colony for {config['product_name']} "
                     "could not be built.")
    else:
        result = (template, analyze_template(template, config["layout"]), None)
    if len(_BUILT_CACHE) >= _BUILT_CACHE_MAX:
        _BUILT_CACHE.clear()
    _BUILT_CACHE[key] = result
    return result


def _scaled(per_planet, planets):
    """Multiplie chaque débit d'un enregistrement par un nombre de planètes.

    Existe parce qu'une étape annonce ce que fait une planète et que le plan a
    besoin de ce que font toutes celles de l'étape.
    """
    return {name: per_hour * planets for name, per_hour in per_planet.items()}


def _plan_stage(product_name, tier, path, draft, demand_per_hour):
    """Une étape du plan : la colonie, ce qu'une planète fait, et combien il en faut.

    Existe pour que chaque nombre de planètes vienne d'une colonie que Build
    sait construire. Ce qu'une planète importe ou fait en trop est lu dans
    l'analyse de cette colonie, jamais recalculé à part.
    """
    supplier_chain, note = _supplier_for(product_name, tier, path)
    chain_name = supplier_chain or "P0 → P1 (Extraction)"
    key = stage_key(chain_name, product_name)
    planet_types = _planet_types_for(chain_name, product_name)
    chosen = draft.planet_choices.get(key)
    planet_type = (chosen if chosen is not None and chosen in planet_types
                   else (planet_types[0] if planet_types else None))
    base = dict(key=key, chain_name=chain_name, product_name=product_name, tier=tier,
                role="extraction" if CHAINS[chain_name].get("extracts") else "factory",
                planet_types=planet_types, planet_type=planet_type,
                demand_per_hour=demand_per_hour, note=note)

    def refused(problem):
        """L'étape qui ne se bâtit pas, avec sa raison et aucune planète."""
        return PlanStage(**base, template=None, per_planet_per_hour=0, planets_exact=0,
                         planets=0, imports_per_hour={}, surplus_per_hour={},
                         problem=problem)

    if supplier_chain is None:
        return refused(f"No chain makes {product_name} on this route.")
    if planet_type is None:
        return refused(f"No planet type can hold a {chain_name} colony for {product_name}.")
    template, analysis, why = _built(builder_config_for(product_name, chain_name,
                                                        planet_type, draft))
    if template is None:
        return refused(why)

    # Des têtes qui ne nourrissent pas toutes les usines : la colonie ne fait
    # que la part que le sol lui donne.
    demand = analysis.get("p0_demand_h", 0)
    fed = min(1, analysis.get("p0_supply_h", 0) / demand) if demand > _EPSILON else 1
    per_planet = analysis["exports"].get(product_name, 0) * fed
    if per_planet <= _EPSILON:
        return refused(f"This colony makes no {product_name}.")
    # Un extracteur affamé montre son propre manque comme un « import » de P0
    # que personne ne transporte : il est déjà compté dans `fed`.
    imports_per_planet = {name: per_hour for name, per_hour in analysis["imports"].items()
                          if NAME_TO_TIER.get(name) != "P0"}
    surplus_per_planet = {name: per_hour for name, per_hour in analysis["exports"].items()
                          if name != product_name and NAME_TO_TIER.get(name) != "P0"}
    planets_exact = demand_per_hour / per_planet
    return PlanStage(**base, template=template, per_planet_per_hour=per_planet,
                     planets_exact=planets_exact,
                     planets=max(1, math.ceil(planets_exact - _EPSILON)),
                     imports_per_hour=_scaled(imports_per_planet, planets_exact),
                     surplus_per_hour=_scaled(surplus_per_planet, planets_exact),
                     problem=None)


def build_plan(draft):
    """Le plan entier : chaque produit demandé, puis tout ce que ses planètes
    importent, jusqu'aux planètes d'extraction.

    Existe pour répondre en une fois à la question posée : combien de planètes,
    de quel type, avec quel gabarit. Les besoins descendent un niveau à la
    fois, du P4 au P1 : une colonie n'importe que des niveaux plus bas, donc
    quand un niveau est atteint, tout ce qu'on lui demande est déjà connu. Les
    débits restent exacts (4,00 planètes comme dans le tableur) ; seules les
    planètes à construire sont arrondies.
    """
    route = route_for_draft(draft)

    def empty(problems):
        """Un plan sans étape, avec ce qui l'empêche."""
        return PlanResult(route=route, stages=(), total_planets=0, extraction_planets=0,
                          factory_planets=0, characters=0, exports={}, imports={},
                          problems=tuple(problems))

    yield_issue = yield_problem(draft.yield_per_head)
    if yield_issue is not None:
        return empty([yield_issue])
    top = _top_tier(draft.targets)
    if route is None or top is None:
        return empty([])
    path = ("P0", *route.via, top)

    demand = {}
    for target in draft.targets:
        if (_planned_tier(target.product_name) is not None
                and target_problem(target) is None):
            demand[target.product_name] = demand.get(target.product_name, 0) + target.per_hour

    stages = []
    problems = []
    for tier in _PLANNED_TIERS:
        names = sorted(name for name in demand if NAME_TO_TIER.get(name) == tier)
        for name in names:
            stage = _plan_stage(name, tier, path, draft, demand.get(name, 0))
            stages.append(stage)
            if stage.problem is not None:
                problems.append(f"{name} ({stage.chain_name}): {stage.problem}")
                continue
            for input_name, per_hour in stage.imports_per_hour.items():
                input_tier = NAME_TO_TIER.get(input_name)
                if input_tier is None or _rank(input_tier) >= _rank(tier):
                    problems.append(f"{name} ({stage.chain_name}) imports {input_name}, "
                                    "which the plan cannot order.")
                    continue
                demand[input_name] = demand.get(input_name, 0) + per_hour

    stages.sort(key=lambda stage: (-_rank(stage.tier),
                                   0 if stage.role == "factory" else 1,
                                   stage.product_name))
    built = [stage for stage in stages if stage.problem is None]
    extraction_planets = sum(stage.planets for stage in built if stage.role == "extraction")
    factory_planets = sum(stage.planets for stage in built if stage.role == "factory")
    total = extraction_planets + factory_planets

    exports, imports = {}, {}
    for stage in built:
        exports[stage.product_name] = stage.demand_per_hour
        for name, per_hour in stage.imports_per_hour.items():
            imports[name] = imports.get(name, 0) + per_hour

    return PlanResult(route=route, stages=tuple(stages), total_planets=total,
                      extraction_planets=extraction_planets,
                      factory_planets=factory_planets,
                      characters=math.ceil(total / max(1, draft.planets_per_character)),
                      exports=exports, imports=imports, problems=tuple(problems))


def with_target(draft, index, target):
    """Le brouillon avec une ligne de produit remplacée, les autres intactes."""
    targets = list(draft.targets)
    targets[index] = target
    return replace(draft, targets=tuple(targets))


def with_planet(draft, stage, planet_type):
    """Le brouillon qui retient le type de planète choisi pour une étape."""
    return replace(draft, planet_choices={**draft.planet_choices, stage.key: planet_type})
