"""Appliquer un plan à une colonie arrangée à la main, sans la reposer.

Le pendant de `stage_plan.py` : celui-ci décide, celui-là fait.

Deux règles, toutes deux venues du webtool :

- **Un refus ne fabrique rien.** Quand rien n'a pu être appliqué, le modèle
  d'origine est rendu *identique par référence*, pour qu'un refus ne crée aucun
  document, ne salisse aucun drapeau et ne relaie aucune colonie.
- **Ce qui a été fait est gardé.** Une édition qui manque de place à mi-chemin
  garde ce qui tenait et dit pourquoi elle s'arrête, plutôt que de tout annuler :
  punir un travail à moitié valable serait pire que de le laisser incomplet.
"""
from src.services.colony_model import (EditError, add_extractor, add_factory,
                                       add_hub, add_production_set,
                                       counter_tally, heads_per_extractor,
                                       kind_of, production_set_count,
                                       production_set_members,
                                       remove_extractor, remove_factory,
                                       remove_hub, remove_production_set,
                                       set_cc_level, set_heads, set_radius_km,
                                       set_yield_per_head)
from src.services.grow_to_supply import grow_to_supply
from src.services.layout_shapes import STANDARD, apply_shape
from src.services.output_target import output_per_factory, sets_for_output
from src.services.template_service import ID_TO_NAME, analyze_template

# Dit sur la planète quand une colonie n'a pas un seul produit de tête dont
# compter les jeux. Les mots de l'outil web, pour que les deux disent pareil.
NO_SET_TO_STEP = ("This colony makes more than one product at its top tier, so it "
                  "has no production set to step — nothing was changed.")

# Dit sur la planète quand *Most that fits* n'a pu ajouter aucun jeu.
NO_SET_FITS = "No further production set fits the command centre's CPU and power."

# Un arrêt qui ne dépend pas de l'exactitude du calcul de budget ; la même
# garde que `grow_to_supply`. Aucun command center ne tient près de 16 jeux.
SET_GROWTH_CEILING = 16

# Le compteur du panneau, et l'opération qui le sert sans rien reposer.
_COUNTERS = (
    ("factories", add_factory, remove_factory),
    ("extractors", add_extractor, remove_extractor),
    ("launch_pads",
     lambda m: add_hub(m, "Launch Pad"), lambda m: remove_hub(m, "Launch Pad")),
    ("storage",
     lambda m: add_hub(m, "Storage Facility"),
     lambda m: remove_hub(m, "Storage Facility")),
)


def _step_to(model, target, key, grow, shrink):
    """Amène un compteur à sa cible, en gardant ce qui a pu être fait.

    Compté par `counter_tally`, dans l'unité du pas de l'opération : un jeu
    d'usines sur P0 → P2, une paire d'extracteurs sur deux ressources. Compter
    des structures ici faisait que 3 ECU demandés en donnaient 4.
    """
    if target is None:
        return model, None
    current = counter_tally(model)[key]
    op = grow if target > current else shrink
    for _ in range(abs(target - current)):
        try:
            model = op(model)
        except EditError as exc:
            return model, str(exc)
    return model, None


def step_output(model, per_hour):
    """Amène la colonie au débit demandé en jeux de production entiers, en
    place : ce que fait *Output per hour* à une colonie déjà sur la scène.

    Existe parce qu'un contrôle de Build ne doit pas déplacer ce que quelqu'un
    a posé (*« please don't move my stuff »*) : l'entrepôt ajouté et les
    structures tirées à la main restent, seuls des jeux entiers partent ou
    arrivent. Pas de verrou « deux produits » ici, contrairement au compteur
    d'usines : ce verrou protège une colonie à plusieurs étages d'une usine
    retirée seule, et un jeu entier la garde équilibrée. `per_hour` None est
    « le plus qui tient », regagné jeu par jeu tant que le budget tient.
    Rend (modèle, refus) ; un refus total rend le modèle d'origine par
    référence. Miroir de `stepOutput` dans l'outil web (2026-11-05).
    """
    members = production_set_members(model.pins)
    sets = production_set_count(model.pins)
    per_set = None
    if members:
        top_product = members[0][0]
        pin = next((p for p in model.pins if p.get("S") == top_product), None)
        if pin is not None:
            per_set = output_per_factory(ID_TO_NAME.get(top_product, ""),
                                         kind_of(pin) or "")
    if sets is None or per_set is None:
        return model, NO_SET_TO_STEP
    if per_hour is None:
        return _grow_sets_to_budget(model)
    return _step_sets(model, sets, sets_for_output(per_hour, per_set))


def _step_sets(model, current, target):
    """Ajoute ou retire des jeux un par un jusqu'à la cible, en gardant ce qui
    a pu être fait et en disant pourquoi ça s'arrête.

    Existe parce que `_step_to` compte par `counter_tally`, qui ne connaît pas
    les jeux d'une colonie à plusieurs étages : ici le compte vient de
    `production_set_count`. Miroir de `stepTo` dans l'outil web.
    """
    working = model
    wanted = max(0, int(target))
    count = current
    while count != wanted:
        op = add_production_set if count < wanted else remove_production_set
        try:
            working = op(working)
        except EditError as exc:
            return working, str(exc)
        count += 1 if count < wanted else -1
    return working, None


def _grow_sets_to_budget(model):
    """Ajoute des jeux un par un tant que le CPU et la puissance tiennent :
    *Most that fits* sur une colonie déjà posée.

    Existe parce que la règle de l'outil — laisser dépasser le budget et le
    montrer en rouge — vaut pour ce que l'utilisateur a choisi, pas pour ce
    que l'outil choisit à sa place ; `grow_to_supply` vérifie le budget pour la
    même raison. Dit pourquoi quand rien n'a pu être ajouté, pour ne jamais
    laisser un contrôle sans effet visible. Miroir de `growSetsToBudget`.
    """
    working = model
    refused = None
    for _ in range(SET_GROWTH_CEILING):
        try:
            candidate = add_production_set(working)
        except EditError as exc:
            refused = str(exc)
            break
        analysis = analyze_template(candidate.to_template())
        if (analysis["cpu_used"] > analysis["cpu_max"]
                or analysis["power_used"] > analysis["power_max"]):
            break
        working = candidate
    if working is model:
        return model, refused or NO_SET_FITS
    return working, None


def apply_retune(model, after):
    """Ré-accorde la colonie aux champs du template, sans déplacer un seul pin.

    Le rayon n'atteint qu'un endroit — `links_cost`, qui facture chaque lien à sa
    longueur — et les pins sont stockés en angles. C'est précisément pourquoi ce
    plan existe : reposer une colonie pour changer un nombre qui ne déplace rien
    était le geste dont on se plaignait.
    """
    refusal = None
    diameter = after.get("planet_diameter")
    if diameter:
        try:
            # Le champ de l'interface porte un rayon ; « planet_diameter » est ce
            # rayon doublé. Le remettre en rayon avant de le poser est la moitié
            # de division qu'il ne faut pas oublier.
            model = set_radius_km(model, diameter / 2.0)
        except EditError as exc:
            refusal = str(exc)
    level = after.get("cc_level")
    if level is not None:
        try:
            model = set_cc_level(model, level)
        except EditError as exc:
            refusal = refusal or str(exc)
    return model, refusal


def apply_edit(model, before, after):
    """Applique les compteurs et le rendement en gardant les structures posées.

    Le rendement fait *grandir* seulement : un rendement abaissé laisse les
    usines où elles sont et la télémétrie dit combien le sol en nourrit encore.
    Supprimer en douce des structures que quelqu'un a posées n'est pas ce que
    doit faire un champ de rendement.
    """
    refusal = None

    # *Output per hour* : des jeux entiers, en place, et seulement quand le
    # débit a changé — None y veut dire « regagner jusqu'au budget », pas
    # « rien », si bien que le rejouer à chaque autre édition referait pousser
    # une colonie qu'on vient de réduire à la main.
    if (after.get("output_per_hour") != before.get("output_per_hour")
            and "output_per_hour" in after):
        model, why = step_output(model, after.get("output_per_hour"))
        refusal = refusal or why

    # Sur P0 → P2, le champ « factories » compte les Advanced et `counter_tally`
    # les jeux — une Advanced par jeu : les deux disent le même nombre, et
    # `add_factory` / `remove_factory` avancent d'un jeu entier depuis le
    # 2026-09-13. Le verrou qui refusait tout nouveau compte n'a plus de raison.
    for key, grow, shrink in _COUNTERS:
        model, why = _step_to(model, after.get(key), key, grow, shrink)
        refusal = refusal or why

    heads = after.get("heads")
    if heads is not None and heads != heads_per_extractor(model):
        try:
            model = set_heads(model, heads)
        except EditError as exc:
            refusal = refusal or str(exc)

    new_yield = after.get("yield_per_head")
    old_yield = before.get("yield_per_head")
    if new_yield and old_yield and new_yield > old_yield:
        # Écrit dans les routes avant de faire pousser : `add_factory` relit le
        # rendement du template pour vérifier qu'un jeu est nourri, et refusait
        # sinon chaque jeu avec « raise the yield per head » — juste après
        # qu'on l'eut relevé. L'ordre de `editStage` dans l'outil web.
        try:
            model = set_yield_per_head(model, new_yield)
        except EditError:
            pass    # une colonie qui n'extrait rien n'a aucune route à réécrire
        # Les compteurs manuels ont déjà dit combien d'usines ils voulaient ;
        # faire pousser par-dessus contredirait le champ qu'on vient d'honorer.
        if after.get("factories") is None:
            growth = grow_to_supply(model, new_yield)
            model = growth.model
            refusal = refusal or growth.refused

    return model, refusal


def stage_takes_shape(source, shape, planner_colony):
    """La colonie de la scène est-elle de celles où se pose la forme du panneau.

    Pas une colonie venue d'ailleurs, qui n'a pas de forme à elle ; pas
    « standard », la mise en page du générateur, qu'on ne ré-applique pas à une
    colonie éditée ; et pas celle d'une ligne de « Ways to build this » ou du
    planificateur P2 mixte (`planner_colony`), qui ne prennent jamais de forme
    — la liste n'offre alors que Standard, mais une forme choisie avant y
    reste. Miroir de `stageTakesShape` dans l'outil web.
    """
    return source == "draft" and bool(shape) and shape != STANDARD and not planner_colony


def shaped_for_stage(template, shape, refusal=None):
    """La colonie redessinée dans la forme du panneau, et quoi dire quand elle ne peut l'être.

    Portage du `shapedForStage` de l'outil web (2026-09-20) : *« if i add/remove
    storage or launch pad or factories, is it possible to redraw the template
    correctly, i mean, the shape i choosen »*. Lancé après chaque édition qui
    change les structures, pour qu'un entrepôt ajouté à une étoile atterrisse
    dans l'étoile plutôt qu'à côté d'un pad.

    `apply_shape` juge et ne détruit rien : une forme qui ne tient plus rend la
    colonie intacte avec la raison, peinte sur la planète. Le refus de
    l'édition passe devant : il parle du changement qu'on vient de demander, la
    note de forme ne parle que de son dessin. À la scène de dire d'abord si la
    forme s'applique (`stage_takes_shape`, et rien de posé à la main).
    """
    shaped, note = apply_shape(template, shape)
    return shaped, refusal or note
