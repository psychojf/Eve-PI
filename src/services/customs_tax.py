"""La taxe de douane d'un plan, sur les valeurs fixes du jeu.

Portage de `WEBTOOL/src/core/customs-tax.ts` (2026-11-06), pour le Planner.
Aucun prix du marché, aucun réseau : le jeu taxe chaque niveau sur une valeur
fixe par unité.
"""
import math
from dataclasses import dataclass

from src.pi_data import NAME_TO_TIER

# La valeur fixe par unité sur laquelle un bureau de douane taxe chaque niveau.
#
# Existe parce que la taxe de douane ne dépend d'aucun prix du marché : le jeu
# la calcule sur ces valeurs fixes, donc le Planner peut la donner sans aucun
# appel réseau. P1 et P4 sont vérifiés sur le tableur qui a motivé le Planner
# (1 % : 12 P4/h → 144 000 ISK/h, 25 920 P1/h → 103 680 ISK/h).
CUSTOMS_BASE_VALUE = {"P0": 5, "P1": 400, "P2": 7_200, "P3": 60_000, "P4": 1_200_000}

# La part de la taxe d'export que paie un import.
#
# Existe parce que le jeu taxe l'entrée à moitié prix : ce même tableur montre
# 51 840 ISK/h d'import pour les mêmes 25 920 P1/h qui en paient 103 680 à
# l'export.
IMPORT_TAX_FACTOR = 0.5


@dataclass(frozen=True)
class CustomsTax:
    """La taxe de douane par heure : à l'export, à l'import, et le total."""
    export_per_hour: float
    import_per_hour: float
    total_per_hour: float


def _export_tax(name, units, rate_percent):
    """Ce que coûtent en douane des unités d'un produit, à l'export, à ce taux.

    Existe pour qu'un nom inconnu soit refusé en le nommant : une commodité
    comptée pour zéro ferait une taxe fausse sans que rien ne le dise.
    """
    tier = NAME_TO_TIER.get(name)
    if tier is None:
        raise ValueError(f"Customs tax: unknown commodity {name}")
    return units * CUSTOMS_BASE_VALUE[tier] * (rate_percent / 100)


def customs_tax_per_hour(exports, imports, rate_percent):
    """La taxe de douane par heure de ces flux, à ce taux.

    Existe pour le Planner : chaque planète du plan exporte ce qu'elle fait et
    importe ce qu'elle mange, et chaque passage par le bureau de douane coûte.
    `exports` et `imports` : nom de commodité → unités par heure. Un taux hors
    de 0 à 100 % n'existe pas dans le jeu et lève une `ValueError`, que l'écran
    évite en refusant la case avant d'appeler. Les sommes se font avec `+=`,
    dans l'ordre des dictionnaires, comme la boucle de l'outil web : `sum()`
    compense ses arrondis et les derniers bits divergeraient.
    """
    if (isinstance(rate_percent, bool) or not isinstance(rate_percent, (int, float))
            or not math.isfinite(rate_percent) or not 0 <= rate_percent <= 100):
        raise ValueError(f"Customs tax rate must be between 0 and 100%, not {rate_percent}")
    export_per_hour = 0
    for name, units in exports.items():
        export_per_hour += _export_tax(name, units, rate_percent)
    import_per_hour = 0
    for name, units in imports.items():
        import_per_hour += _export_tax(name, units, rate_percent) * IMPORT_TAX_FACTOR
    return CustomsTax(export_per_hour=export_per_hour, import_per_hour=import_per_hour,
                      total_per_hour=export_per_hour + import_per_hour)
