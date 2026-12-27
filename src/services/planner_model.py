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

Depuis le 2026-11-30, portage de l'outil web du 2026-11-19 : chaque ligne peut
prendre, au lieu de la colonie auto-générée, une colonie du joueur — de sa
bibliothèque ou collée — à condition qu'elle tourne la même chaîne que la
ligne (`template_chain`). Le moteur de groupes (fixes / le reste) est porté
entier ; l'écran ne fait que des lignes à un groupe, comme le web.

Depuis le 2026-12-26, chaque niveau se bâtit ou s'achète (`tier_choices`), et la
liste « How » n'existe plus : JF voulait choisir ce qu'il achète et ce qu'il
bâtit, pas une route qui commence par une extraction qu'il ne fera pas.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from dataclasses import dataclass, field, replace
from typing import Optional

from src.pi_data import (CHAINS, COMMODITIES, COMMODITY_SIZE, DEFAULT_COLLECTION_HOURS,
                         DEFAULT_YIELD_PER_HEAD, HTIF_PLANET_TYPES, NAME_TO_TIER,
                         PLANET_RESOURCES, PLANET_TYPES)
from src.services.template_service import (ID_TO_NAME, STRUCT_ID_TO_NAME, TemplateService,
                                           analyze_template, find_recipe)

_TIER_ORDER = ("P0", "P1", "P2", "P3", "P4")
_PLANNED_TIERS = ("P4", "P3", "P2", "P1")
_EPSILON = 1e-9
_EXTRACTED_P1 = "P0 → P1 (Extraction)"
# La planète qui raffine du P0 acheté : aucune tête, que des usines.
_BOUGHT_P0 = "P0 → P1 (Factory)"
# Le plus grand entier qu'un nombre JavaScript tient exactement :
# `Number.isSafeInteger` du web borne un compte de planètes saisi.
_MAX_SAFE_INTEGER = 2 ** 53 - 1

# Les usines, celles dont le schéma dit quel niveau une colonie fabrique sur
# place. Miroir de `PRODUCTION_FACILITIES` (analysis.ts) ; écrit ici plutôt que
# pris à `colony_model`, qui importe ce qui importe ce module.
_PRODUCTION_FACILITIES = frozenset({"Basic Industry Facility",
                                    "Advanced Industry Facility",
                                    "High-Tech Industry Facility"})
# Le type de planète d'un gabarit, par son `Pln` : un gabarit collé ne dit pas
# son type autrement.
_PLANET_BY_ID = {planet_id: name for name, planet_id in PLANET_TYPES.items()}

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
class GroupSource:
    """D'où vient la colonie d'un groupe : générée (« live ») ou gabarit du
    joueur (« template »).

    `planet_type` ne sert qu'à « live » : le type choisi, None pour le premier
    possible. `origin` (« library » ou « pasted »), `name` et `template` ne
    servent qu'à « template » : la ligne garde le nom et une copie du gabarit,
    pas un chemin, comme le web garde le nom et pas l'identifiant de stockage.
    """
    kind: str
    planet_type: Optional[str] = None
    origin: Optional[str] = None
    name: Optional[str] = None
    template: Optional[dict] = None


@dataclass(frozen=True)
class PlanGroupDraft:
    """Un groupe de planètes d'une ligne, tel que l'écran le règle.

    `planets` : un nombre fixe de planètes, ou None pour couvrir le reste du
    besoin. Miroir de `PlanGroupDraft` dans l'outil web.
    """
    id: str
    source: GroupSource
    planets: Optional[int] = None


@dataclass(frozen=True)
class PlanGroup:
    """Un groupe compté : sa colonie, ce qu'une planète fait, et combien il en faut.

    `source` : « live », « library » ou « pasted ». `fixed` : un compte saisi
    plutôt que le reste. `problem` : pourquoi ce groupe ne compte pas ; les
    autres groupes de la ligne gardent leurs planètes.
    """
    id: str
    source: str
    name: str
    chain_name: Optional[str]
    role: str
    planet_type: Optional[str]
    planet_types: tuple
    template: Optional[dict]
    per_planet_per_hour: float
    supplied_per_hour: float
    planets_exact: float
    planets: int
    fixed: bool
    imports_per_hour: dict
    surplus_per_hour: dict
    problem: Optional[str]


@dataclass(frozen=True)
class NearbySettings:
    """Où chercher les planètes du plan, quand le joueur le demande.

    `jumps` vaut NaN tant que la case ne contient pas un nombre.
    `high_sec_only` : le parcours ne passe que par des portes high-sec, jamais
    à travers du low-sec.
    """
    enabled: bool = False
    system_name: str = ""
    jumps: float = 3
    high_sec_only: bool = False


@dataclass(frozen=True)
class PlannerDraft:
    """Tout ce que l'écran Planner règle.

    `via` : les niveaux où les marchandises s'arrêtent entre le sol et le
    produit le plus avancé — ("P1",) est *Extraction → P1 → P4*, la route du
    tableur. Gardé tel que demandé même quand il ne va plus aux produits, pour
    qu'un P4 retiré puis remis retrouve sa route ; `route_for_draft` le relit
    contre les produits du moment. `planet_choices` : le type de planète choisi
    pour une étape, par `stage_key`. `groups` : les groupes d'une ligne, par
    produit ; une ligne absente prend la colonie auto-générée. `nearby` : lu
    par `planet_placement` seulement, qui nomme des planètes et n'en compte
    jamais. `buy_tiers` : les niveaux achetés au complet ; `buy_products` : les
    produits achetés un par un, gardés même quand le plan ne les demande plus.
    """
    targets: tuple = ()
    via: tuple = ("P1",)
    command_center_level: int = 5
    yield_per_head: float = DEFAULT_YIELD_PER_HEAD
    tax_rate_percent: float = 10
    planets_per_character: int = 6
    planet_choices: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    nearby: NearbySettings = NearbySettings()
    buy_tiers: tuple = ()
    buy_products: tuple = ()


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
    `problem` : pourquoi la colonie auto-générée ne peut pas se bâtir ; ses
    planètes ne comptent pas. `groups` : les groupes comptés, le premier donnant
    le type de planète et le gabarit de la ligne. `shortfall_per_hour` : ce que
    des groupes tous fixes laissent manquer.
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
    groups: tuple = ()
    shortfall_per_hour: float = 0


@dataclass(frozen=True)
class PlanNeed:
    """Un ingrédient que les planètes du plan consomment, fabriqué ou acheté."""
    product_name: str
    tier: str
    per_hour: float
    m3_per_hour: float
    bought: bool


@dataclass(frozen=True)
class TierProduct:
    """Un produit d'un niveau, et s'il s'achète."""
    product_name: str
    bought: bool


@dataclass(frozen=True)
class TierChoice:
    """La ligne « Build or buy » d'un niveau : sa source, et ses produits un par un.

    `source` : "own" (ses propres planètes ; pour le P0, l'extraction), "shared"
    (les planètes qui s'en servent) ou "buy". `shared_with` : le niveau de ces
    planètes. `used` : faux quand plus rien dans le plan ne s'en sert, et qu'il
    n'y a donc rien à choisir.
    """
    tier: str
    source: str
    options: tuple
    shared_with: str
    products: tuple
    used: bool
    note: Optional[str]


@dataclass(frozen=True)
class PlanResult:
    """Le plan entier : ses étapes (niveau le plus haut d'abord, usines avant
    extractions à niveau égal), ses comptes, ce qui passe par un bureau de
    douane, et pourquoi il est incomplet — vide quand chaque planète se bâtit.
    `needs` : tous les ingrédients du plan, P0 compris et en premier.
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
    needs: tuple = ()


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

    Existe pour dire quelles combinaisons de « Build or buy » le générateur sait
    bâtir. La première, celle qui extrait du P1 (le cas du tableur), sert aussi
    de plan de départ.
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


def route_for_draft(draft):
    """La route que le plan suit pour ces produits.

    Existe parce que la route choisie peut ne plus convenir quand les produits
    changent : elle est gardée si elle va encore, raccourcie aux niveaux sous le
    nouveau sommet si cela suffit, et sinon la route par défaut est prise — que
    « Build or buy » affiche, donc rien ne change sans se voir.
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


def _stop_for(tier):
    """Le niveau par lequel la route doit passer pour qu'on achète celui-ci.

    Existe pour le P0 : on ne l'achète pas « sur la route », on l'achète pour les
    planètes qui en font du P1. Une planète P0 → P2 creuse le sien.
    """
    return "P1" if tier == "P0" else tier


def _via_below_top(draft, below):
    """Les niveaux d'arrêt du brouillon, avec ceux-ci sous le produit le plus avancé.

    Existe pour qu'un choix fait pendant qu'un P2 est demandé ne fasse pas
    oublier ce qui était choisi pour le P3 : l'arrêt attend que le P4 revienne.
    """
    top = _top_tier(draft.targets)
    return tuple(tier for tier in _TIER_ORDER
                 if tier in below or (top is not None and _rank(tier) >= _rank(top)
                                      and tier in draft.via))


def _made_on_site(plan, tier):
    """Les produits de ce niveau que des planètes du plan font pour elles-mêmes.

    Existe parce qu'une planète P1 → P4 fait ses P3 sur place : ils n'ont pas de
    ligne dans le plan, mais le joueur doit les voir pour pouvoir les acheter.
    Lu dans les usines de la colonie, parce qu'elle peut n'en faire qu'une part
    et importer le reste. Miroir de `madeOnSite`.
    """
    found = set()
    stop = _stop_for(tier)
    for stage in plan.stages:
        if _rank(stage.tier) <= _rank(stop):
            continue
        for group in stage.groups:
            for pin in (group.template or {}).get("P", ()):
                made = ID_TO_NAME.get(pin.get("S"))
                if made is None or NAME_TO_TIER.get(made) != stop:
                    continue
                found.add(find_recipe(made)["input"][0][0] if tier == "P0" else made)
    return found


def _is_bought(draft, product_name, tier):
    """Vrai si cet ingrédient s'achète au lieu de se fabriquer.

    Existe pour que le plan et les cases à cocher lisent la même règle : un
    niveau acheté au complet, ou le produit coché seul.
    """
    return tier in draft.buy_tiers or product_name in draft.buy_products


def tier_choices(draft, plan):
    """Les lignes « Build or buy », un niveau à la fois, du P0 vers le P4.

    Existe pour que le joueur choisisse ce qu'il achète et ce qu'il bâtit, et que
    le plan en découle, au lieu de choisir une route qui commence toujours par
    une extraction. Un niveau dont le plan ne se sert plus le dit au lieu
    d'offrir des choix qui ne feraient rien. Miroir de `tierChoices`.
    """
    top = _top_tier(draft.targets)
    if plan.route is None or top is None:
        return ()
    via = plan.route.via
    choices = []
    for tier in _TIER_ORDER[:_rank(top)]:
        needs = [need for need in plan.needs if need.tier == tier]
        on_site = _made_on_site(plan, tier)
        ticked = {need.product_name for need in needs if need.bought}
        products = tuple(TierProduct(name, name in ticked) for name in
                         sorted({need.product_name for need in needs} | on_site))
        bought = not on_site and (all(product.bought for product in products) if products
                                  else tier in draft.buy_tiers)
        own = tier == "P0" or tier in via
        shared_with = next((entry for entry in _TIER_ORDER if _rank(entry) > _rank(tier)
                            and (entry == top
                                 or (entry == "P2" if tier == "P1" else entry in via))), top)
        # Bâti sur place partout où c'est possible : ce qui ne l'est pas est nommé.
        apart = [] if own or bought else [need.product_name for need in needs if not need.bought]
        short = [name for name in apart if name in on_site]
        never = [name for name in apart if name not in on_site]
        lines = []
        if short:
            lines.append(f"The {shared_with} planets cannot make enough of: "
                         f"{', '.join(short)}. Separate planets make the rest.")
        if never:
            lines.append(f"The {shared_with} planets cannot make: "
                         f"{', '.join(never)}. Separate planets do.")
        choices.append(TierChoice(
            tier=tier,
            source="buy" if bought else "own" if own else "shared",
            options=("own", "buy") if tier == "P0" else ("own", "shared", "buy"),
            shared_with=shared_with,
            products=products,
            # Un plan encore vide n'a rien décidé : les choix restent offerts.
            used=bool(products) or not plan.stages,
            note=" ".join(lines) or None))
    return tuple(choices)


def tier_changes(before, after, chosen):
    """Ce qu'un choix a changé dans les autres niveaux, en phrases.

    Existe parce que certaines combinaisons n'ont pas de planète : acheter le P0
    demande des planètes qui font du P1. Le plan s'ajuste, et le dit.
    """
    def via(draft):
        """Les niveaux d'arrêt du plan de ce brouillon."""
        route = route_for_draft(draft)
        return () if route is None else route.via

    def buys_raw(draft):
        """Vrai si ce brouillon achète du P0."""
        return "P0" in draft.buy_tiers or any(NAME_TO_TIER.get(name) == "P0"
                                              for name in draft.buy_products)

    old = via(before)
    lines = [f"{tier} now has separate planets." for tier in via(after)
             if tier != chosen and tier not in old]
    # Un produit fait sur la planète qui s'en sert n'y arrive pas du marché.
    if chosen is not None and chosen not in via(after) and chosen not in after.buy_tiers:
        unticked = [name for name in before.buy_products
                    if NAME_TO_TIER.get(name) == chosen and name not in after.buy_products]
        if unticked:
            lines.append(f"Built again, not bought: {', '.join(unticked)}.")
    if chosen not in ("P0", None) and buys_raw(before) and not buys_raw(after):
        lines.append("P0 is extracted again.")
    return lines


def _with_fitting_p1_groups(draft):
    """Le brouillon sans les colonies du joueur qui ne vont plus à leur ligne P1.

    Existe parce qu'acheter un P0 change la planète qui en fait du P1 : une
    colonie qui creuse ne mange pas de P0 acheté, et l'inverse. La ligne revient
    à la colonie auto-générée, et l'écran le dit.
    """
    def fits(name, rows):
        """Vrai si chaque groupe de la ligne tourne la chaîne qui fait ce P1."""
        if NAME_TO_TIER.get(name) != "P1":
            return True
        chain_name = _p1_chain(draft, name)
        for row in rows:
            source = row.source
            if source.kind == "template":
                if template_chain(source.template, draft.yield_per_head) != chain_name:
                    return False
            elif (source.planet_type is not None
                    and source.planet_type not in _planet_types_for(chain_name, name)):
                return False
        return True

    return replace(draft, groups={name: rows for name, rows in draft.groups.items()
                                  if fits(name, rows)})


def with_tier_source(draft, plan, tier, source):
    """Le brouillon où ce niveau vient de cette source ("own", "shared" ou "buy").

    Existe pour que chaque choix tienne à lui seul : quand il lui faut un autre
    niveau sur ses propres planètes, le brouillon l'y met, et `tier_changes` le
    dit. Les produits cochés un par un laissent la place au choix, sauf quand le
    niveau ne fait que changer de planètes et qu'ils peuvent encore s'acheter.
    """
    via = draft.via if plan.route is None else plan.route.via
    top = _top_tier(draft.targets)
    buy_tiers = tuple(entry for entry in draft.buy_tiers if entry != tier)
    moves = source == "own" and any(entry.tier == tier and entry.source == "shared"
                                    for entry in tier_choices(draft, plan))
    buy_products = tuple(name for name in draft.buy_products
                         if moves or NAME_TO_TIER.get(name) != tier)
    if source == "shared":
        below = tuple(entry for entry in via if entry != tier)
        if top is None or "+".join(below) not in {route.id for route in plan_routes(top)}:
            # Aucune chaîne ne saute à la fois P1 et P2 : l'un des deux garde ses planètes.
            below = (*below, "P2" if tier == "P1" else "P1")
        return _with_fitting_p1_groups(replace(
            draft, via=_via_below_top(draft, below),
            buy_tiers=tuple(entry for entry in buy_tiers if _stop_for(entry) != tier),
            buy_products=tuple(name for name in buy_products
                               if _stop_for(NAME_TO_TIER.get(name, "P0")) != tier)))
    return _with_fitting_p1_groups(replace(
        draft,
        via=(draft.via if source == "own" and tier == "P0"
             else _via_below_top(draft, (*via, _stop_for(tier)))),
        buy_tiers=(*buy_tiers, tier) if source == "buy" else buy_tiers,
        buy_products=buy_products))


def with_product_bought(draft, plan, product_name, buy):
    """Le brouillon où ce seul produit s'achète, ou se fabrique de nouveau.

    Existe pour décocher un produit d'un niveau acheté au complet sans perdre
    les autres : le niveau redevient alors une liste de produits cochés. Un
    produit que des planètes faisaient pour elles-mêmes ne s'achète que si son
    niveau en sort : il passe alors sur ses propres planètes.
    """
    others = tuple(name for name in draft.buy_products if name != product_name)
    tier = NAME_TO_TIER.get(product_name)
    if buy:
        via = draft.via
        if tier is not None and product_name in _made_on_site(plan, tier):
            now = draft.via if plan.route is None else plan.route.via
            via = _via_below_top(draft, (*now, _stop_for(tier)))
        return _with_fitting_p1_groups(
            replace(draft, via=via, buy_products=(*others, product_name)))
    if tier not in draft.buy_tiers:
        return _with_fitting_p1_groups(replace(draft, buy_products=others))
    siblings = tuple(need.product_name for need in plan.needs
                     if need.tier == tier and need.product_name != product_name)
    return _with_fitting_p1_groups(
        replace(draft, buy_tiers=tuple(t for t in draft.buy_tiers if t != tier),
                buy_products=(*others, *siblings)))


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


def builder_config_for(product_name, chain_name, planet_type, draft,
                       radius_km=PLANNER_RADIUS_KM):
    """La config complète du panneau de Build qui construit la colonie d'une étape.

    Existe pour que le Planner et Build ne puissent pas diverger : le plan
    compte la colonie de cette config, et « Open in Build » pose ce même
    panneau. Complète plutôt qu'un correctif de quelques champs, pour qu'un
    réglage laissé dans Build (compteurs manuels, forme, stockage, débit) ne
    change pas la colonie ouverte. `radius_km` : celui d'une planète nommée, ou
    les 5 000 km sur lesquels le plan compte. Miroir de `builderDraftFor`.
    """
    return {
        "product_name": product_name,
        "chain_name": chain_name,
        "planet_type": planet_type,
        "cc_level": draft.command_center_level,
        "planet_diameter": radius_km * 2.0,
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


def _p1_chain(draft, product_name):
    """La chaîne qui fait ce P1 : l'extraction, ou l'usine nourrie de P0 acheté.

    Existe parce que chaque P1 vient d'un seul P0 : l'acheter remplace
    l'extracteur par des usines, pour ce P1 et lui seul.
    """
    resources = _ground_resources(product_name)
    return (_BOUGHT_P0 if resources and _is_bought(draft, resources[0], "P0")
            else _EXTRACTED_P1)


def _supplier_for(product_name, tier, path, draft):
    """La chaîne qui fabrique ce produit dans cette route, et ce qu'il faut
    dire si la route a dû céder.

    Existe pour appliquer une seule règle à tous les produits du plan : chaque
    produit vient du niveau de la route juste en dessous de lui. Un P3 importé
    par une planète P1 → P4 sur *Extraction → P1 → P4* vient donc de P1 → P3.
    Seule exception : un P2 qu'aucune planète ne peut extraire seule est
    fabriqué à partir de P1, et l'étape le dit.
    """
    if tier == "P1":
        return _p1_chain(draft, product_name), None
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


def _explicit_groups_for(draft, product_name):
    """Les groupes enregistrés pour ce produit, ou None.

    Existe pour garder le choix d'une ligne quand la route change : les groupes
    vivent par produit, pas par étape.
    """
    groups = (draft.groups or {}).get(product_name)
    return tuple(groups) if groups else None


def _implicit_group_for(draft, product_name, chain_name, candidates):
    """Le groupe auto-généré d'une ligne sans groupe, sur le type de planète
    retenu pour l'étape tant qu'il convient encore.

    Existe pour qu'une ligne jamais touchée garde le choix de planète fait
    avant que les groupes existent (`planet_choices`).
    """
    chosen = None if chain_name is None else draft.planet_choices.get(
        stage_key(chain_name, product_name))
    return PlanGroupDraft(
        id="default",
        source=GroupSource("live", planet_type=chosen if chosen is not None
                           and chosen in candidates else None),
        planets=None)


def groups_for_product(draft, product_name):
    """Les groupes d'une ligne pour l'écran : ceux enregistrés, ou la colonie
    auto-générée qui couvre le besoin.

    Miroir de `groupsForProduct` dans l'outil web.
    """
    explicit = _explicit_groups_for(draft, product_name)
    if explicit is not None:
        return explicit
    tier = _planned_tier(product_name)
    route = route_for_draft(draft)
    chain_name = (None if tier is None or route is None
                  else _supplier_for(product_name, tier, route.via, draft)[0])
    candidates = () if chain_name is None else _planet_types_for(chain_name, product_name)
    return (_implicit_group_for(draft, product_name, chain_name, candidates),)


def with_groups(draft, product_name, groups):
    """Le brouillon avec les groupes d'une ligne remplacés, les autres intacts.

    Aucun groupe ramène la ligne à la colonie auto-générée. Miroir de
    `withGroups`.
    """
    updated = {**(draft.groups or {}), product_name: tuple(groups)}
    if not groups:
        del updated[product_name]
    return replace(draft, groups=updated)


def builder_config_for_group(stage, group, draft):
    """La config de Build qui ouvre la colonie générée d'un groupe, ou None
    pour un gabarit du joueur, qui s'ouvre tel quel.

    Existe pour « Open in Build » d'une ligne : un groupe « live » s'ouvre avec
    son propre type de planète et sa chaîne. Miroir de `builderPatchForGroup`.
    """
    if group.source == "live" and group.chain_name is not None:
        return builder_config_for(stage.product_name, group.chain_name,
                                  group.planet_type, draft)
    return None


def _add_rates(total, rates):
    """Additionne des débits par produit dans `total`.

    Existe pour transmettre chaque import d'une ligne à son fournisseur, tous
    groupes confondus.
    """
    for name, per_hour in rates.items():
        total[name] = total.get(name, 0) + per_hour


def colony_output(analysis, product_name):
    """Ce qu'une colonie exporte vraiment d'un produit, par heure.

    Existe parce que des têtes qui ne nourrissent pas toutes les usines ne
    donnent qu'une part du débit nominal, et que le plan et le choix des
    planètes doivent comparer le même chiffre. Sans extracteur, tout le P0 est
    importé et rien ne manque. Miroir de `colonyOutput`.
    """
    demand, supply = analysis.get("p0_demand_h", 0), analysis.get("p0_supply_h", 0)
    fed = min(1, supply / demand) if demand > _EPSILON and supply > _EPSILON else 1
    return analysis["exports"].get(product_name, 0) * fed


def _group_rates(group, analysis, product_name, fixed_planets, remaining):
    """Les débits d'un groupe : au plein régime pour un compte fixe, au prorata
    du besoin pour celui qui prend le reste.

    Existe pour que chaque nombre vienne de l'analyse de la colonie du groupe,
    jamais recalculé à part. Miroir de `groupRates`.
    """
    makes_nothing = (f"This colony makes no {product_name}." if group.source == "live"
                     else f"This template makes no {product_name}.")
    per_planet = colony_output(analysis, product_name)
    if per_planet <= _EPSILON:
        # Un gabarit du joueur garde sa colonie : il peut la rouvrir pour voir
        # pourquoi elle ne convient pas.
        return replace(group, template=None if group.source == "live" else group.template,
                       problem=makes_nothing)
    if fixed_planets is None and remaining <= _EPSILON:
        return replace(group, per_planet_per_hour=per_planet)

    planets_exact = fixed_planets if fixed_planets is not None else remaining / per_planet
    supplied = remaining if fixed_planets is None else fixed_planets * per_planet
    planets = (fixed_planets if fixed_planets is not None
               else max(1, math.ceil(planets_exact - _EPSILON)))
    # Un extracteur affamé montre son propre manque comme un « import » de P0
    # que personne ne transporte : `colony_output` l'a déjà compté. Celui d'une
    # usine, lui, s'achète.
    imports_per_planet = {name: per_hour for name, per_hour in analysis["imports"].items()
                          if group.role == "factory" or NAME_TO_TIER.get(name) != "P0"}
    surplus_per_planet = {name: per_hour for name, per_hour in analysis["exports"].items()
                          if name != product_name and NAME_TO_TIER.get(name) != "P0"}
    surplus = _scaled(surplus_per_planet, planets_exact)
    if supplied > remaining:
        surplus[product_name] = supplied - remaining
    return replace(group, per_planet_per_hour=per_planet, supplied_per_hour=supplied,
                   planets_exact=planets_exact, planets=planets,
                   imports_per_hour=_scaled(imports_per_planet, planets_exact),
                   surplus_per_hour=surplus)


def _primary_export(analysis):
    """Le produit le plus avancé qu'une colonie exporte, ou None s'il y en a
    deux au même niveau.

    Existe parce que le surplus d'un étage inférieur ne doit pas masquer
    l'export principal. Miroir de `primaryExport`.
    """
    highest = ""
    product = None
    for name in analysis["exports"]:
        tier = NAME_TO_TIER.get(name)
        if tier is None or tier < highest:
            continue
        product = None if tier == highest else name
        highest = tier
    return product


def _has_extraction(template):
    """Vrai si une unité d'extraction a des têtes : sans tête, elle ne nourrit
    rien en P0.
    """
    return any((pin.get("H") or 0) > 0
               and STRUCT_ID_TO_NAME.get(pin.get("T")) == "Extractor Control Unit"
               for pin in template.get("P", []))


def _chain_for_analysis(template, analysis):
    """La chaîne qu'une colonie tourne vraiment, ou None.

    Existe pour la règle de JF : une ligne de la section P3 → P4 n'offre que des
    colonies P3 → P4. La chaîne se lit sur les usines posées (le niveau sous le
    plus bas qu'elles fabriquent), pas sur l'import le plus bas : une colonie
    Nano-Factory P3 → P4 importe un P1 et reste P3 → P4. Miroir de
    `chainForAnalysis`.
    """
    product = _primary_export(analysis)
    target = None if product is None else NAME_TO_TIER.get(product)
    if target is None:
        return None
    if _has_extraction(template):
        return _chain_between("P0", target)
    lowest = len(_TIER_ORDER)
    for pin in template.get("P", []):
        structure = STRUCT_ID_TO_NAME.get(pin.get("T"))
        if structure not in _PRODUCTION_FACILITIES or pin.get("S") is None:
            continue
        output = ID_TO_NAME.get(pin.get("S"))
        tier = None if output is None else NAME_TO_TIER.get(output)
        if tier is not None:
            lowest = min(lowest, _rank(tier))
    if not 0 < lowest < len(_TIER_ORDER):
        return None
    if lowest == 1 and target == "P1":
        # Deux chaînes vont de P0 à P1 ; sans extracteur, c'est celle du P0 acheté.
        return _BOUGHT_P0
    return _chain_between(_TIER_ORDER[lowest - 1], target)


def _analysis_options(yield_per_head):
    """Les options d'analyse au rendement du plan, ou celles par défaut."""
    return {} if yield_per_head is None else {"yield_per_head": yield_per_head}


def template_chain(template, yield_per_head=None):
    """La chaîne d'un gabarit, ou None : un menu ne propose une colonie que pour
    sa chaîne de production réelle. Miroir de `templateChain`.
    """
    analysis = analyze_template(template, _analysis_options(yield_per_head))
    return _chain_for_analysis(template, analysis)


def makes_per_hour(template, product_name, yield_per_head):
    """Ce qu'une colonie produit de ce produit, par heure, au rendement du plan.

    Existe pour dire avant l'ajout ce que le groupe apportera, et pour refuser
    tout de suite un gabarit qui ne fait pas le produit de la ligne.
    """
    analysis = analyze_template(template, {"yield_per_head": yield_per_head})
    return analysis["exports"].get(product_name, 0)


def row_template_problem(template, stage, yield_per_head):
    """Pourquoi cette colonie ne peut pas planifier cette ligne, ou None.

    Existe pour la règle de JF : une ligne de la section P3 → P4 n'offre que des
    colonies P3 → P4, jamais une P1 → P4 qui fait pourtant le même produit. La
    bibliothèque est filtrée par cette règle, et un collage hors chaîne est
    refusé avec les choix qui l'accepteraient. Miroir de `rowTemplateProblem`.
    """
    if makes_per_hour(template, stage.product_name, yield_per_head) <= _EPSILON:
        return f"This colony makes no {stage.product_name}, so it cannot plan this row."
    chain = template_chain(template, yield_per_head)
    if chain is None:
        return ("PI Nexus cannot tell which chain this colony runs: "
                "it must make one top product.")
    if chain == stage.chain_name:
        return None
    source, target = CHAINS[chain]["source_tier"], CHAINS[chain]["target_tier"]
    if source == "P0" and target == "P1" and stage.tier == "P1":
        # Les deux chaînes P0 → P1 se choisissent par la case du P0.
        return (f"This is a {chain} colony and this row is {stage.chain_name}. To use it, "
                f"{'untick' if CHAINS[chain].get('extracts') else 'tick'} its P0 in "
                "Build or buy.")
    between = _TIER_ORDER[_rank(source) + 1:_rank(target)]
    steps = []
    if between:
        steps.append(f"put {' and '.join(between)} on the same planet as the {target}")
    if source != "P0":
        steps.append(f"give {source} separate planets or buy it")
    return (f"This is a {chain} colony and this row is {stage.chain_name}. "
            f"To use it, in Build or buy: {', and '.join(steps)}.")


@dataclass(frozen=True)
class _Placement:
    """Ce qu'une étape sait de sa colonie générée, pour chacun de ses groupes."""
    product_name: str
    role: str
    planet_types: tuple
    live_chain: Optional[str]


def _is_whole_count(value):
    """Un nombre entier exact, comme `Number.isSafeInteger` du web."""
    return (_is_number(value) and float(value).is_integer()
            and abs(value) <= _MAX_SAFE_INTEGER)


def _plan_group(group, placement, draft, remaining, extra_rest=False):
    """Le groupe compté, ou son refus, isolé des autres groupes de la ligne.

    Existe pour qu'un gabarit qui ne convient pas ne fasse pas tomber toute la
    ligne. Miroir de `planGroup`.
    """
    source, planets = group.source, group.planets
    if extra_rest:
        count_problem = "Only one group can take the rest."
    elif planets is not None and (not _is_whole_count(planets) or planets < 1):
        count_problem = "Fixed planets must be a whole number of at least 1."
    else:
        count_problem = None
    product_name = placement.product_name

    def blank(kind, name, chain_name, role, planet_type, planet_types, template):
        """Le groupe sans planète ni débit, avec le refus de son compte s'il y en a un."""
        return PlanGroup(id=group.id, source=kind, name=name, chain_name=chain_name,
                         role=role, planet_type=planet_type, planet_types=planet_types,
                         template=template, per_planet_per_hour=0, supplied_per_hour=0,
                         planets_exact=0, planets=0, fixed=planets is not None,
                         imports_per_hour={}, surplus_per_hour={}, problem=count_problem)

    if source.kind == "live":
        live_chain, planet_types = placement.live_chain, placement.planet_types
        planet_type = (source.planet_type if source.planet_type is not None
                       else (planet_types[0] if planet_types else None))
        live = blank("live", "Auto-generated colony", live_chain, placement.role,
                     planet_type, planet_types, None)
        if count_problem is not None:
            return live
        if live_chain is None:
            return replace(live, problem=f"No chain makes {product_name} on this route.")
        if planet_type is None:
            return replace(live, problem=f"No planet type can hold a {live_chain} colony "
                                         f"for {product_name}.")
        if planet_type not in planet_types:
            return replace(live, problem=f"A {live_chain} colony for {product_name} "
                                         f"cannot use a {planet_type} planet.")
        template, analysis, why = _built(builder_config_for(product_name, live_chain,
                                                            planet_type, draft))
        if template is None:
            return replace(live, problem=why)
        return _group_rates(replace(live, template=template), analysis, product_name,
                            planets, remaining)

    template = source.template or {}
    analysis = analyze_template(template, {"yield_per_head": draft.yield_per_head})
    extracts = _has_extraction(template)
    planet_type = _PLANET_BY_ID.get(template.get("Pln"))
    own = blank(source.origin or "pasted", source.name or "",
                _chain_for_analysis(template, analysis),
                "extraction" if extracts else "factory", planet_type,
                () if planet_type is None else (planet_type,), source.template)
    if count_problem is not None:
        return own
    if (not extracts and placement.live_chain != _BOUGHT_P0
            and any(NAME_TO_TIER.get(name) == "P0" for name in analysis["imports"])):
        return replace(own, problem="This template imports P0 without an extractor. "
                                    "The plan cannot supply P0.")
    return _group_rates(own, analysis, product_name, planets, remaining)


def _settle_groups(group_drafts, placement, draft, demand_per_hour):
    """Compte les groupes d'une ligne : les fixes d'abord, puis celui qui prend
    le reste. Rend (groupes, planets_exact, planets, imports, surplus, manque).

    Miroir de `settleGroups`.
    """
    remaining = demand_per_hour
    fixed_first = []
    for group in group_drafts:
        fixed = None if group.planets is None else _plan_group(group, placement, draft,
                                                               remaining)
        remaining = max(0, remaining - (fixed.supplied_per_hour if fixed is not None else 0))
        fixed_first.append((group, fixed))
    has_rest = False
    groups = []
    for group, fixed in fixed_first:
        if fixed is not None:
            groups.append(fixed)
            continue
        groups.append(_plan_group(group, placement, draft, remaining, has_rest))
        has_rest = True

    planets_exact = 0
    planets = 0
    imports, surplus = {}, {}
    for group in groups:
        planets_exact += group.planets_exact
        planets += group.planets
        _add_rates(imports, group.imports_per_hour)
        _add_rates(surplus, group.surplus_per_hour)
    shortfall = 0 if has_rest or remaining <= _EPSILON else remaining
    return groups, planets_exact, planets, imports, surplus, shortfall


def _plan_stage(product_name, tier, path, draft, demand_per_hour):
    """Une étape du plan : ses groupes, ce qu'une planète fait, et combien il en faut.

    Existe pour que chaque nombre de planètes vienne d'une colonie que Build
    sait construire, ou d'un gabarit du joueur lu par la même analyse. Miroir
    de `planStage`.
    """
    supplier_chain, note = _supplier_for(product_name, tier, path, draft)
    chain_name = supplier_chain or _EXTRACTED_P1
    key = stage_key(chain_name, product_name)
    planet_types = _planet_types_for(chain_name, product_name)
    role = "extraction" if CHAINS[chain_name].get("extracts") else "factory"
    placement = _Placement(product_name, role, planet_types, supplier_chain)
    explicit = _explicit_groups_for(draft, product_name)
    drafts = (explicit if explicit is not None
              else (_implicit_group_for(draft, product_name, chain_name, planet_types),))
    groups, planets_exact, planets, imports, surplus, shortfall = _settle_groups(
        drafts, placement, draft, demand_per_hour)
    first = groups[0] if groups else None
    return PlanStage(
        key=key, chain_name=chain_name, product_name=product_name, tier=tier, role=role,
        planet_types=planet_types,
        planet_type=first.planet_type if first is not None else None,
        template=first.template if first is not None else None,
        per_planet_per_hour=next((group.per_planet_per_hour for group in groups
                                  if group.problem is None), 0),
        demand_per_hour=demand_per_hour, planets_exact=planets_exact, planets=planets,
        imports_per_hour=imports, surplus_per_hour=surplus, note=note,
        problem=(first.problem if first is not None else None) if explicit is None else None,
        groups=tuple(groups), shortfall_per_hour=shortfall)


def _locale2(value):
    """Un nombre écrit comme `toLocaleString("en-US", {maximumFractionDigits: 2})` :
    séparateurs de milliers, deux décimales au plus, la moitié vers le haut.
    """
    text = f"{Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"
    return text.rstrip("0").rstrip(".")


def build_plan(draft):
    """Le plan entier : chaque produit demandé, puis tout ce que ses planètes
    importent, jusqu'aux planètes d'extraction.

    Existe pour répondre en une fois à la question posée : combien de planètes,
    de quel type, avec quel gabarit. Les besoins descendent un niveau à la
    fois, du P4 au P1 : une colonie n'importe que des niveaux plus bas, donc
    quand un niveau est atteint, tout ce qu'on lui demande est déjà connu. Un
    ingrédient acheté s'arrête là : aucune planète ne le fait, ni ce qu'il
    demanderait. Un produit voulu par le joueur est toujours fabriqué. Les
    débits restent exacts (4,00 planètes comme dans le tableur) ; seules les
    planètes à construire sont arrondies. Miroir de `buildPlan`.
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
    needed = {}
    for tier in _PLANNED_TIERS:
        names = sorted(name for name in demand if NAME_TO_TIER.get(name) == tier)
        for name in names:
            stage = _plan_stage(name, tier, path, draft, demand.get(name, 0))
            stages.append(stage)
            if stage.problem is not None:
                problems.append(f"{name} ({stage.chain_name}): {stage.problem}")
            else:
                for index, group in enumerate(stage.groups, start=1):
                    if group.problem is not None:
                        problems.append(f"{name} (group {index}, {group.name}): "
                                        f"{group.problem}")
            if stage.shortfall_per_hour > 0:
                # Arrondi comme le tableau l'affiche : un reste flottant ne doit
                # pas se lire 15.999999.
                problems.append(f"{name}: fixed groups are "
                                f"{_locale2(stage.shortfall_per_hour)} units/h short.")
            # Le P0 de chaque P1 est nommé même quand il s'extrait : c'est sa case à cocher.
            raw = find_recipe(name) if tier == "P1" else None
            if raw:
                resource, quantity = raw["input"][0]
                if resource not in stage.imports_per_hour:
                    needed[resource] = stage.demand_per_hour * quantity / raw["output"]
            for input_name, per_hour in stage.imports_per_hour.items():
                input_tier = NAME_TO_TIER.get(input_name)
                if input_tier is None or _rank(input_tier) >= _rank(tier):
                    problems.append(f"{name} ({stage.chain_name}) imports {input_name}, "
                                    "which the plan cannot order.")
                    continue
                needed[input_name] = needed.get(input_name, 0) + per_hour
                if not _is_bought(draft, input_name, input_tier):
                    demand[input_name] = demand.get(input_name, 0) + per_hour

    stages.sort(key=lambda stage: (-_rank(stage.tier),
                                   0 if stage.role == "factory" else 1,
                                   stage.product_name))
    extraction_planets = 0
    factory_planets = 0
    exports, imports = {}, {}
    for stage in stages:
        supplied = 0
        for group in stage.groups:
            if group.role == "extraction":
                extraction_planets += group.planets
            else:
                factory_planets += group.planets
            supplied += group.supplied_per_hour
        if supplied > 0:
            exports[stage.product_name] = supplied
        _add_rates(imports, stage.imports_per_hour)
    total = extraction_planets + factory_planets
    needs = []
    for name, per_hour in needed.items():
        tier = NAME_TO_TIER[name]
        needs.append(PlanNeed(product_name=name, tier=tier, per_hour=per_hour,
                              m3_per_hour=per_hour * COMMODITY_SIZE[tier],
                              bought=_is_bought(draft, name, tier)))
    needs.sort(key=lambda need: (_rank(need.tier), need.product_name))

    return PlanResult(route=route, stages=tuple(stages), total_planets=total,
                      extraction_planets=extraction_planets,
                      factory_planets=factory_planets,
                      characters=math.ceil(total / max(1, draft.planets_per_character)),
                      exports=exports, imports=imports, problems=tuple(problems),
                      needs=tuple(needs))


def with_target(draft, index, target):
    """Le brouillon avec une ligne de produit remplacée, les autres intactes."""
    targets = list(draft.targets)
    targets[index] = target
    return replace(draft, targets=tuple(targets))


def with_planet(draft, stage, planet_type):
    """Le brouillon qui retient le type de planète choisi pour une étape, ou
    qui l'oublie (None).
    """
    choices = {**draft.planet_choices, stage.key: planet_type}
    if planet_type is None:
        del choices[stage.key]
    return replace(draft, planet_choices=choices)
