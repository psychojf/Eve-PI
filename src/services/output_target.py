"""*Output per hour* en usines : ce qu'une usine sort par heure, et les jeux
de production qu'un débit demande.

Portage de `WEBTOOL/src/core/output-target.ts` (2026-11-05). Module feuille :
il ne lit que `pi_data`, pour que `stage_edit` et `build_output` puissent
l'importer sans cycle avec `template_service`.
"""
import math

from src.pi_data import (CYCLE_HOURS, RECIPES_P0_P1, RECIPES_P1_P2, RECIPES_P2_P3,
                         RECIPES_P3_P4)

# Les recettes, du palier le plus haut au plus bas, comme `find_recipe` les
# parcourt : un nom n'apparaît que dans une table.
_RECIPES = (RECIPES_P3_P4, RECIPES_P2_P3, RECIPES_P1_P2, RECIPES_P0_P1)


def output_per_factory(product_name, facility):
    """Ce qu'une usine qui fabrique ce produit sort par heure, ou None pour un
    produit ou une usine inconnus.

    Existe parce qu'*Output per hour* compte en unités par heure alors que les
    colonies se construisent en usines : 3/h par usine P3, 5/h par usine P2,
    1/h par usine haute technologie, 40/h par usine de base (20 toutes les
    30 minutes). La recette et le cycle de l'usine le disent, rien n'est codé
    en dur par niveau.
    """
    recipe = next((table[product_name] for table in _RECIPES if product_name in table),
                  None)
    cycle_hours = CYCLE_HOURS.get(facility)
    if recipe is None or cycle_hours is None or cycle_hours <= 0:
        return None
    return recipe["output"] / cycle_hours


def sets_for_output(per_hour, per_set):
    """Les jeux de production qu'il faut pour au moins ce débit, jamais moins
    d'un.

    Existe pour que la colonie d'un débit demandé et l'édition en place
    arrondissent de la même façon : vers le haut, parce qu'un débit sert à
    nourrir quelque chose en aval. L'epsilon absorbe le bruit des flottants
    (0,3 / 0,1 donne 2,999…), pas une vraie fraction de jeu.
    """
    return max(1, math.ceil(per_hour / per_set - 1e-9))
