"""*Output per hour* sur le panneau Build : pourquoi le champ est grisé, le
plafond d'usines qu'il envoie au générateur, ses options, et l'alerte quand la
colonie bâtie n'est pas le débit demandé.

Portage de `outputTargetReason`, `targetFactoryCap`, `outputTargetView` et
`outputTargetNote` (`WEBTOOL/src/features/builder/builder-model.ts`,
2026-11-05), demandé par Gunny sur Discord : *« I like to produce at 9 units / h
on all my P1–P3 planets, not just the ones with 6 input materials »*. Sans Tk,
pour que les règles du champ se testent sans rendu.

`config` est partout celle du panneau (`_bom_config`) : product_name,
chain_name, planet_type, cc_level, planet_diameter, et `layout` qui porte
`output_per_hour` (le débit gardé par l'utilisateur, None pour « le plus qui
tient ») et, cases manuelles cochées, `factories`.
"""
import math
from dataclasses import dataclass
from typing import Optional

from src.pi_data import CHAINS
from src.services.colony_model import production_set_members
from src.services.output_target import output_per_factory, sets_for_output
from src.services.template_service import (CONFIGURABLE_CHAINS, TemplateService,
                                           analyze_template)

# La seule chaîne d'usines que le champ ne sait pas dimensionner : une seule
# usine haute technologie y est toute la colonie.
_P1_TO_P4 = "P1 → P4 (Factory)"


def js_number(value):
    """Un nombre écrit comme JavaScript l'écrit : `9` et non `9.0`.

    Existe parce que les libellés du champ sont ceux de l'outil web mot pour
    mot, et que Python écrit un flottant entier avec sa décimale.
    """
    number = float(value)
    if number.is_integer() and abs(number) < 1e21:
        return str(int(number))
    return repr(number)


def _layout(config):
    """Les options d'implantation de la config, jamais None."""
    return config.get("layout") or {}


def _positive(value):
    """Un débit qui veut dire quelque chose : un nombre fini au-dessus de 0.

    Existe parce que 0, un négatif ou rien veulent tous dire « le plus
    possible », comme le 0 des compteurs manuels.
    """
    if value is None or isinstance(value, bool):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and number > 0


def _js_round(value):
    """`Math.round` de JavaScript : la moitié monte, là où `round` de Python
    arrondit au pair.
    """
    return math.floor(value + 0.5)


def is_started(config):
    """Le produit, la chaîne et la planète sont-ils choisis.

    Existe parce que rien ne se mesure avant ces trois choix ; miroir de
    `isStarted` dans l'outil web.
    """
    return bool(config.get("product_name") and config.get("chain_name")
                and config.get("planet_type"))


def output_target_reason(config, variants_on=False):
    """Pourquoi *Output per hour* ne s'applique pas, dans les mots affichés
    après l'étiquette du champ, ou None quand il s'applique.

    Existe parce que le champ n'agit que sur les chaînes d'usines qu'on peut
    dimensionner par jeux de production, et qu'un champ grisé sans raison est
    un contrôle qui a l'air cassé. L'ordre suit la cascade du panneau : chaîne,
    planète, puis ce que la chaîne permet, puis ce qui décide à sa place.
    `variants_on` : la fenêtre « Ways to build this » est ouverte ou une de ses
    lignes est sur la scène — elle compare chaque façon au plus qui tient.
    """
    chain = config.get("chain_name")
    if not chain:
        return "choose a chain first"
    if not config.get("planet_type"):
        return "choose a planet first"
    if (CHAINS.get(chain) or {}).get("extracts"):
        return ("an extraction colony is sized by its heads: set the yield, "
                "or the counts manually")
    if chain == _P1_TO_P4:
        return "one High-Tech plant is the whole colony: 1/h"
    if variants_on:
        return "Ways to build this compares every way at the most that fits"
    # Seulement sur une chaîne qui lit les compteurs manuels : le panneau ne
    # les envoie que case cochée, et une chaîne à géométrie figée ne les lit pas.
    factories = _layout(config).get("factories")
    if chain in CONFIGURABLE_CHAINS and _positive(factories):
        return "Factories under Manual counts decides it"
    return None


def output_step(config):
    """Ce qu'un jeu de production de cette config fabrique par heure, ou None
    sans produit ni chaîne.

    Existe parce que le pas du champ dépend de l'usine du dernier étage de la
    chaîne : 3/h pour un P3, que la colonie parte du P1 ou du P2.
    """
    product, chain = config.get("product_name"), config.get("chain_name")
    if not product or not chain or chain not in CHAINS:
        return None
    return output_per_factory(product, CHAINS[chain]["facility"])


def target_factory_cap(config, variants_on=False):
    """Le plafond d'usines du dernier étage que le débit demandé impose au
    générateur, ou None pour la colonie la plus grosse qui rentre.

    Existe pour qu'un seul endroit décide si *Output per hour* s'applique :
    jamais quand le champ est grisé, jamais pour un débit nul ou négatif.
    """
    if output_target_reason(config, variants_on) is not None:
        return None
    per_hour = _layout(config).get("output_per_hour")
    if not _positive(per_hour):
        return None
    step = output_step(config)
    return None if step is None else sets_for_output(float(per_hour), step)


@dataclass(frozen=True)
class OutputTargetView:
    """Ce que le champ *Output per hour* affiche pour une config.

    `disabled_reason` : pourquoi il est grisé, None tant qu'il s'applique.
    `step` : ce qu'un jeu fabrique par heure. `set_size` : les usines d'un jeu.
    `most_per_hour` : ce que fait la colonie la plus grosse qui rentre.
    `options` : les débits en jeux entiers sous ce maximum, du plus haut au
    plus bas. `note` : l'alerte quand la colonie bâtie n'est pas le débit
    demandé.
    """
    disabled_reason: Optional[str]
    step: Optional[float] = None
    set_size: Optional[int] = None
    most_per_hour: Optional[float] = None
    options: tuple = ()
    note: Optional[str] = None


def _built(config, layout, service):
    """La colonie que le générateur bâtit pour cette config et ces options,
    avec son analyse, ou None quand le command center ne la nourrit pas.
    """
    template = service.generate({**config, "layout": layout})
    if template is None:
        return None
    return template, analyze_template(template, layout)


def output_target_view(config, variants_on=False, built_analysis=None, most=None,
                       service=None):
    """Tout ce que le champ affiche pour cette config : sa raison d'être
    grisé, ses options, son pas et l'alerte.

    Existe pour que le panneau n'ait rien à calculer. Les options viennent de
    la colonie la plus grosse qui rentre, bâtie à part : ce sont les débits qui
    existent vraiment ici. `built_analysis` est l'analyse de la colonie que le
    panneau vient de bâtir avec le débit demandé, et `most` le couple
    (template, analyse) de la plus grosse quand le panneau l'a déjà ; ce qui
    manque est bâti ici.
    """
    reason = output_target_reason(config, variants_on)
    step = output_step(config) if reason is None else None
    closed = OutputTargetView(disabled_reason=reason, step=step)
    if reason is not None or step is None or not is_started(config):
        return closed

    service = service or TemplateService()
    layout = _layout(config)
    if most is None:
        most = _built(config, {**layout, "output_per_hour": None, "factory_cap": None},
                      service)
    if most is None:
        return closed
    template, analysis = most
    members = production_set_members(template["P"])
    most_per_hour = analysis["exports"].get(config["product_name"], 0)
    options = []
    sets = _js_round(most_per_hour / step) - 1
    while sets >= 1:
        options.append(sets * step)
        sets -= 1

    if built_analysis is None and _positive(layout.get("output_per_hour")):
        # Le plafond se recalcule ici, comme `previewBuild` le fait du brouillon :
        # une config venue d'ailleurs que du panneau n'en porte pas.
        capped = _built(config, {**layout,
                                 "factory_cap": target_factory_cap(config, variants_on)},
                        service)
        built_analysis = None if capped is None else capped[1]
    return OutputTargetView(
        disabled_reason=None, step=step,
        set_size=None if members is None else sum(per_set for _, per_set in members),
        most_per_hour=most_per_hour, options=tuple(options),
        note=output_target_note(config, step, built_analysis))


def output_target_note(config, step, built_analysis):
    """L'alerte sous le champ quand la colonie bâtie ne fait pas le débit
    demandé, ou None quand elle le fait.

    Existe parce qu'un débit qu'on ne peut pas tenir n'est jamais refusé en
    silence : le panneau le garde, et ceci dit ce qui a été bâti à la place et
    pourquoi — le command center est trop petit, ou le débit n'est pas un
    nombre entier de jeux.
    """
    asked = _layout(config).get("output_per_hour")
    if not _positive(asked) or built_analysis is None:
        return None
    asked = float(asked)
    product = config["product_name"]
    built = built_analysis["exports"].get(product, 0)
    if built == asked:
        return None
    if built < asked:
        return (f"Asked for {js_number(asked)}/h — built {js_number(built)}/h, the most "
                f"a level-{config['cc_level']} command centre fits here.")
    return (f"Asked for {js_number(asked)}/h — built {js_number(built)}/h: {product} "
            f"comes in steps of {js_number(step)}/h.")


def output_choices(view, asked):
    """Les lignes de la liste, dans l'ordre, chacune (libellé, débit ou None).

    Existe parce que le débit demandé reste affiché même quand il n'est pas un
    des débits de cette colonie — un command center plus petit, un autre
    produit — plutôt que de lire « Most that fits » par-dessus en douce ;
    l'alerte dit ce qui a été bâti à la place. Un débit gardé qui est
    exactement le plus de cette colonie est un vrai débit, offert en tête.
    Les libellés de `BuildInspector` dans l'outil web, mot pour mot.
    """
    most = view.most_per_hour
    first = "Most that fits" if most is None else f"Most that fits — {js_number(most)}/h"
    choices = [(first, None)]
    rates = list(view.options)
    if asked is not None and most is not None and float(asked) == most:
        rates = [float(asked)] + rates
    for rate in rates:
        if view.step is None or view.set_size is None:
            label = f"{js_number(rate)}/h"
        else:
            factories = (rate / view.step) * view.set_size
            noun = "factory" if factories == 1 else "factories"
            label = f"{js_number(rate)}/h — {js_number(factories)} {noun}"
        choices.append((label, rate))
    if asked is not None and not any(rate == float(asked) for rate in rates):
        choices.append((f"{js_number(asked)}/h (asked)", float(asked)))
    return choices


def output_hint(view):
    """La ligne sous un champ actif : le pas, et les usines de chaque jeu.

    Existe parce qu'une liste de débits ne dit pas pourquoi ils vont par 3 :
    `Steps of 3/h, 5 factories each.`
    """
    if view.step is None or view.disabled_reason is not None:
        return None
    if view.set_size is None:
        return f"Steps of {js_number(view.step)}/h."
    noun = "factory" if view.set_size == 1 else "factories"
    return f"Steps of {js_number(view.step)}/h, {view.set_size} {noun} each."
