"""Combien de Storage Facilities amèneraient une colonie à son intervalle de ramassage.

Portage de `storage-suggestion.ts` de l'outil web (2026-09-13 et 2026-09-14),
demandé sur une colonie Nano-Factory P1 → P4 qui, pour 72 h demandées, tenait
39,9 h : *« i should be able to add storage at least no?? »*. Le moteur savait
le faire — deux entrepôts routés par add_hub, 87,7 h, dans le budget — et
l'écran ne le proposait pas.

Quand pas même un entrepôt ne tient dans le budget, la suggestion échange de la
production contre de la place : le moins de jeux de production retirés qui
laissent le stockage atteindre l'intervalle. Et quand il n'y a rien à échanger,
`higher_tier_chain` propose le même produit fabriqué à partir du palier du
dessus.

Depuis le portage du 2026-09-22 (outil web, 2026-09-19), chaque colonie que la
recherche touche est routée comme le fait « Route storage to factories » : la
suggestion mesurait une colonie et en appliquait une autre, qui demandait
encore ce bouton pour tenir les heures annoncées.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import NamedTuple, Optional

from src.services.colony_model import (EditError, ParseError, add_hub, parse_colony,
                                       production_set_count, production_set_members,
                                       remove_production_set, route_hubs)
from src.services.template_service import (CHAINS, ID_TO_NAME, TemplateService,
                                           analyze_template, storage_limit)

# Assez pour trouver toute vraie réponse, et une borne au travail de chaque rendu.
MOST_STORAGE_TRIED = 12


@dataclass(frozen=True)
class StorageSuggestion:
    """La réponse, sous l'une de quatre formes.

    - « reaches » : `count` entrepôts, le moins qui tiennent l'intervalle ;
    - « most » : le meilleur nombre trouvé, qui ne l'atteint pas ;
    - « trade » : `sets` jeux de production retirés puis `count` entrepôts
      ajoutés, `output_share` étant la part du produit encore exportée, et
      `reaches` faux quand c'est seulement l'échange qui achète le plus d'heures ;
    - « none » : rien à proposer, pour la raison `reason` — « budget »,
      « room » ou « no-gain ».

    `hours` est ce que lira « Storage lasts » une fois appliquée, et `template`
    la colonie avec les entrepôts posés, reliés et routés.
    """
    kind: str
    count: int = 0
    hours: float = 0.0
    template: Optional[dict] = None
    sets: int = 0
    output_share: float = 1.0
    reaches: bool = True
    reason: Optional[str] = None


class ChainSwitch(NamedTuple):
    """Le même produit fabriqué à partir d'un palier plus haut."""
    chain_name: str
    # Le palier dont part la nouvelle chaîne, et qu'elle fait donc venir.
    from_tier: str
    # Le produit fabriqué ensuite, sur le produit fabriqué avant.
    output_ratio: float
    # Ce que lit « Storage lasts » sur la nouvelle colonie, avant tout entrepôt.
    hours: float


def _fits_budget(analysis):
    """Vrai si la colonie analysée tient dans le CPU et le PWR de son Command Center."""
    return (analysis["cpu_used"] <= analysis["cpu_max"]
            and analysis["power_used"] <= analysis["power_max"])


def _route_all(model):
    """Chaque launch pad et entrepôt relié aux usines qu'il peut nourrir, ou la colonie telle quelle.

    Ce que fait « Route storage to factories », fait ici pour que la suggestion
    appliquée ne laisse pas ce bouton encore à presser. add_hub route
    l'entrepôt qu'il ajoute, mais les pads déjà posés gardent les routes du
    générateur — une marchandise chacun — et une usine ne puise que dans un
    stock qui a une route vers elle. Sur les 2 864 colonies que Build sait
    générer, router le reste vaut des heures sur 144 des 1 456 à qui l'on
    propose du stockage : une P1 → P3 lisait 85,1 h avec l'entrepôt posé et
    98,7 h une fois les pads routés. Ça ne coûte jamais d'heures, et une route
    ne coûte ni CPU ni énergie. Miroir de `routeAll` dans l'outil web.

    route_hubs refuse quand il n'ajoute rien, ce qui ici n'est pas un échec :
    la colonie est déjà routée.
    """
    try:
        return route_hubs(model)
    except EditError:
        return model


def _grow_storage(start, start_hours, options):
    """Des entrepôts ajoutés un à un tant qu'ils tiennent et achètent des heures.

    S'arrête au premier nombre qui tient l'intervalle. Renvoie (meilleur, raison
    de l'arrêt), le meilleur étant (nombre, heures, template) ou None.
    """
    model = start
    best = None
    for count in range(1, MOST_STORAGE_TRIED + 1):
        try:
            model = _route_all(add_hub(model, "Storage Facility"))
        except EditError:
            return best, "room"
        grown = model.to_template()
        analysis = analyze_template(grown, options)
        if not _fits_budget(analysis):
            return best, "budget"
        if analysis["buffer_hours"] <= (best[1] if best else start_hours) + 1e-9:
            return best, "no-gain"
        best = (count, analysis["buffer_hours"], copy.deepcopy(grown))
        if analysis["buffer_hours"] >= options["collection_hours"]:
            return best, "no-gain"
    return best, "no-gain"


def storage_suggestion(template, collection_hours, yield_per_head, min_sets=1):
    """Combien d'entrepôts amèneraient une colonie à son intervalle de ramassage.

    `min_sets` est le moins de jeux de production que l'échange peut laisser :
    les jeux qu'*Output per hour* a demandés (2026-11-05). Un par défaut, ce
    qui est l'échange de toujours.

    Route d'abord la colonie — voir `_route_all`, et `count` 0 pour celles à
    qui rien d'autre ne manque — puis ajoute des entrepôts un à un avec
    add_hub, en routant après chacun, et garde le moins qui tiennent
    l'intervalle. S'arrête au budget, faute de place, ou dès qu'un de plus
    n'achète rien : le stockage n'allonge une tournée que quand ce qui s'épuise
    en premier peut y être tenu, et la sortie d'un mineur qui attend au launch
    pad ne le peut pas.

    Quand pas même un entrepôt ne tient dans le budget, échange de la production
    contre de la place : 120 colonies P1 → P3 à 168 h manquaient de CPU pour un
    seul ; un jeu retiré en achète deux et 175 h à 75 % de la sortie.

    None quand la colonie tient déjà l'intervalle, ou que l'éditeur ne sait pas
    lire son implantation. Miroir de `storageSuggestion` dans l'outil web.
    """
    options = {"collection_hours": collection_hours, "yield_per_head": yield_per_head}
    base = analyze_template(template, options)
    if not (base["buffer_hours"] < collection_hours):
        return None
    try:
        model = parse_colony(template)
    except ParseError:
        return None

    # Router ce qui est déjà là vient d'abord, et suffit parfois : 48 des
    # colonies que Build génère ne manquent leur intervalle que parce que les
    # pads nourrissent une marchandise chacun — une P1 → P3 à 48 h lit 29,9 h
    # sans routes et 54,8 h routée. Y proposer un entrepôt, ce serait demander du
    # CPU, de l'énergie et une place pour acheter ce qu'une route donne gratis.
    routed = _route_all(model)
    routed_template = routed.to_template()
    routed_analysis = analyze_template(routed_template, options)
    if routed_analysis["buffer_hours"] >= collection_hours:
        return StorageSuggestion("reaches", count=0, hours=routed_analysis["buffer_hours"],
                                 template=routed_template)

    best, stopped = _grow_storage(routed, routed_analysis["buffer_hours"], options)
    if best is not None:
        count, hours, grown = best
        return StorageSuggestion("reaches" if hours >= collection_hours else "most",
                                 count=count, hours=hours, template=grown)
    # Router sans atteindre l'intervalle, quand aucun entrepôt ne s'ajoute
    # par-dessus, vaut mieux que le refus d'avant : des heures pour rien, et la
    # colonie garde toutes ses usines. Seulement quand le chiffre a bougé, pour
    # que le bouton n'apparaisse jamais sans rien derrière.
    routing_alone = (StorageSuggestion("most", count=0, hours=routed_analysis["buffer_hours"],
                                       template=routed_template)
                     if routed_analysis["buffer_hours"] > base["buffer_hours"] else None)
    if stopped != "budget":
        return routing_alone or StorageSuggestion("none", reason=stopped)
    # Un pad qui se remplit de produit ne manque pas de stockage, quoi que dise
    # le budget. `_grow_storage` regarde le budget avant le gain, donc sur une
    # colonie sans CPU ni énergie de reste il s'arrête sur « budget » sans
    # apprendre que l'entrepôt n'aurait rien acheté : un entrepôt ne reçoit que
    # des routes qui nourrissent des usines, il tient des entrées, jamais le
    # produit. Seize usines haute technologie sur deux pads les remplissent de
    # Nano-Factories en 25 h, et « aucun entrepôt ne tient dans le budget »
    # envoyait chercher un budget qui n'aurait pas bougé ce chiffre. Porté du
    # web 2026-11-30.
    product_fills_the_pads = storage_limit(routed_analysis) == "pads"
    return (_trade_for_storage(routed, base, options, min_sets)
            or routing_alone
            or StorageSuggestion("none",
                                 reason="no-gain" if product_fills_the_pads else "budget"))


def _trade_for_storage(model, base, options, min_sets=1):
    """Le moins de jeux de production qui achètent un stockage à l'intervalle,
    sinon le plus d'heures — sans jamais en laisser moins que `min_sets`, pour
    qu'un débit choisi ne soit pas échangé dans le dos de l'utilisateur.
    """
    members = production_set_members(model.pins)
    sets = production_set_count(model.pins)
    floor = max(1, min_sets)
    if members is None or sets is None or sets <= floor:
        return None
    product_name = ID_TO_NAME.get(members[0][0], "")
    before = base["exports"].get(product_name, 0)

    working = model
    best = None
    for removed in range(1, sets - floor + 1):
        try:
            # Routée de nouveau après la coupe : retirer un jeu libère les pads
            # qui le nourrissaient, et les heures d'où l'on mesure doivent être
            # les vraies de la colonie rognée.
            working = _route_all(remove_production_set(working))
        except EditError:
            break
        trimmed = analyze_template(working.to_template(), options)
        grown = _grow_storage(working, trimmed["buffer_hours"], options)[0]
        if grown is None:
            continue
        count, hours, template = grown
        after = analyze_template(template, options)["exports"].get(product_name, 0)
        candidate = StorageSuggestion(
            "trade", count=count, hours=hours, template=template, sets=removed,
            output_share=after / before if before > 0 else 0,
            reaches=hours >= options["collection_hours"])
        if candidate.reaches:
            return candidate
        if best is None or candidate.hours > best.hours:
            best = candidate
    return best


_CHAIN_TIERS = re.compile(r"^P(\d) → P(\d) \(Factory\)$")


def higher_tier_chain(config, variants_on=False):
    """Le même produit fabriqué à partir d'un palier plus haut, quand une chaîne d'usines existe.

    Chaque chaîne est bâtie à son propre plafond d'*Output per hour*, recalculé
    depuis le débit gardé (`variants_on` le grise, comme sur le panneau) : à
    débit demandé, les deux colonies font la même sortie, ce que le bouton dit
    alors (« the same output »). Miroir de `previewBuilder(reconcileBuilderDraft(
    {...draft, chainName}))` dans l'outil web.

    Pour une colonie qui n'a rien à échanger : une colonie P1 → P4 est un seul
    jeu de production, donc aucun jeu ne peut partir pour faire de la place.
    Faire venir le P2 au lieu de le fabriquer libère la plus grande part du
    budget : 24 colonies sans énergie pour un entrepôt fabriquent trois fois la
    sortie depuis P2, et la plupart prennent alors du stockage.

    `config` est celle du panneau (`_bom_config`). Miroir de `higherTierChain`.
    """
    product = config.get("product_name")
    chain = config.get("chain_name")
    if not (product and chain and config.get("planet_type")):
        return None
    current = _CHAIN_TIERS.match(chain)
    if current is None:
        return None
    low, high = int(current.group(1)), int(current.group(2))
    target = None
    for name, info in CHAINS.items():
        if product not in info["recipes"]:
            continue
        tiers = _CHAIN_TIERS.match(name)
        if (tiers is not None and int(tiers.group(1)) == low + 1
                and int(tiers.group(2)) == high and low + 1 < high):
            target = name
            break
    if target is None:
        return None

    # Import tardif : build_output importe ce que ce module importe déjà, et
    # rien ici n'en a besoin avant la recherche d'une chaîne.
    from src.services.build_output import target_factory_cap
    service = TemplateService()
    options = config.get("layout") or {}

    def made(chain_name):
        """L'analyse de la colonie que cette chaîne générerait, ou None si elle
        ne se bâtit pas.
        """
        chained = {**config, "chain_name": chain_name}
        layout = dict(options)
        layout["factory_cap"] = target_factory_cap({**chained, "layout": layout},
                                                   variants_on=variants_on)
        template = service.generate({**chained, "layout": layout})
        if template is None:
            return None
        return analyze_template(template, layout)

    before, after = made(chain), made(target)
    if before is None or after is None:
        return None
    was = before["exports"].get(product, 0)
    return ChainSwitch(chain_name=target, from_tier=f"P{low + 1}",
                       output_ratio=after["exports"].get(product, 0) / was if was > 0 else 0,
                       hours=after["buffer_hours"])
