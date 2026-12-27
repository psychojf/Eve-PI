"""L'écran Planner : ce qu'il faut de planètes pour des produits à un débit, et
le gabarit de chacune.

Portage de `WEBTOOL/src/features/planner/PlannerScreen.tsx` (2026-11-06), pour
remplacer un tableur tenu à la main par un contact de JF : on entre ce qu'on
veut produire et comment, et on voit aussitôt combien de planètes de chaque
sorte, sur quel type de planète, et la colonie de chacune — à copier pour EVE
ou à ouvrir dans Build. Aucun prix et aucun appel réseau : la taxe de douane se
calcule sur les valeurs fixes du jeu.

Depuis le 2026-12-25, *Where to build* nomme une planète proche d'un système de
départ pour chaque colonie (`planet_placement.py`, outil web du 2026-12-12).
Depuis le 2026-12-26, *Build or buy* dit d'où vient chaque niveau (extrait,
bâti sur ses planètes ou sur celles qui s'en servent, acheté), et ce qui
s'achète va dans la liste *To buy*. La liste *How* n'existe plus.

Le brouillon vit sur l'application (`app._planner_draft`) et non ici, pour
qu'un plan survive à l'aller-retour vers Build et à la reconstruction de
l'interface quand la taille du texte change.
"""
import json
import math
import tkinter as tk
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from tkinter import ttk

from src.pi_data import PLANET_TYPES
from src.services.customs_tax import customs_tax_per_hour
from src.services.planet_placement import (NearbyView, colony_for_planet, jumps_problem,
                                           missing_text, nearby_planets, row_key)
from src.services.planner_model import (PLANNER_RADIUS_KM, GroupSource, PlanGroupDraft,
                                        PlanTarget, build_plan, makes_per_hour,
                                        plannable_products, row_template_problem,
                                        target_problem, tax_rate_problem, tier_changes,
                                        tier_choices, with_groups, with_planet,
                                        with_product_bought, with_target, with_tier_source,
                                        yield_problem)
from src.services.scout_universe import MAX_JUMPS, MIN_JUMPS, jump_count
from src.ui.system_suggest import SystemSuggestions

# Le mois du tableur : 365 jours × 24 h ÷ 12.
HOURS_PER_MONTH = 730
HOURS_PER_DAY = 24
# Les cases de produits par rangée dans « Build or buy » : un plan de P4 a neuf P1.
_BOXES_PER_ROW = 6
_COMMAND_CENTRE_LEVELS = (0, 1, 2, 3, 4, 5)
_PLANETS_PER_CHARACTER = (1, 2, 3, 4, 5, 6)
_CHOOSE_PRODUCT = "Choose a product"
# Le délai avant de refaire le plan après une frappe : chaque chiffre tapé ne
# doit pas rebâtir trente colonies.
_REFRESH_DELAY_MS = 250
# Le gris de ce qui est désactivé. Hors palette exprès : le `fg_dim` de certains
# thèmes est doré ou bleu vif, et une case éteinte y paraissait allumée.
_GREYED = "#7d8590"
# Le menu Template d'une ligne. Une liste Tk ne sait pas grouper ses lignes :
# l'origine passe dans le libellé, comme le niveau dans la liste des produits.
_AUTO_GENERATED = "Auto-generated"
_LIBRARY_PREFIX = "Library: "
_PASTED_PREFIX = "Pasted: "
_PASTE_CHOICE = "Paste JSON…"
# Avec un départ, un type que personne n'a choisi n'est pas « Barren » : c'est
# celui de la planète trouvée, et la liste doit le dire.
_ANY_TYPE = "Any nearby type"
# Le nom d'une colonie collée : son commentaire de jeu, raccourci.
_PASTED_NAME_LENGTH = 60
_PLANET_NAMES = {planet_id: name for name, planet_id in PLANET_TYPES.items()}


def _pi():
    """Le module PI, importé tard : c'est lui qui importe celui-ci."""
    import PI
    return PI


def _rounded(value, digits):
    """La valeur arrondie à `digits` décimales, la moitié vers le haut.

    Existe parce que l'outil web écrit ses nombres avec `toLocaleString` et
    `toFixed`, qui arrondissent la valeur exacte du flottant en éloignant la
    moitié de zéro, là où Python arrondit au pair : 0,125 s'y lit 0,13.
    """
    return Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def whole(value):
    """Un nombre entier lisible, séparateurs de milliers compris.

    Existe parce que le plan aligne des débits et des taxes qui vont de
    quelques unités à des centaines de millions, et qu'ils doivent se lire d'un
    coup d'œil.
    """
    return f"{int(_rounded(value, 0)):,}"


def rate(value):
    """Un débit à deux décimales au plus, sans zéros inutiles.

    Existe parce qu'une planète d'extraction P2 fait 10/h et qu'une étape peut
    en demander 0,13 : arrondir à l'entier ferait mentir les petits débits.
    """
    text = f"{_rounded(value, 2):,.2f}"
    return text.rstrip("0").rstrip(".")


def fixed2(value):
    """Deux décimales exactement : la colonne « planets needed » du tableur."""
    return f"{_rounded(value, 2):.2f}"


def number_from(text):
    """Lit une case numérique, vide comprise.

    Existe parce qu'une case vidée doit rester vide et afficher son alerte, au
    lieu de redevenir 0 sous le curseur pendant qu'on tape.
    """
    text = text.strip()
    if not text:
        return math.nan
    try:
        return float(text)
    except ValueError:
        return math.nan


def shown(value):
    """Ce qu'une case numérique affiche pour une valeur, vide si elle n'en a pas.

    Existe en miroir de `number_from` : une valeur illisible s'affiche vide, et
    l'alerte sous la case dit pourquoi. Un nombre entier s'écrit sans « .0 »,
    comme dans l'outil web.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def pasted_name(template):
    """Le nom d'un gabarit collé : son commentaire de jeu, raccourci, ou un nom
    générique.

    Existe parce que le commentaire est le seul nom qu'un gabarit d'EVE porte,
    et qu'une ligne du tableau ne peut pas afficher un commentaire de 400
    caractères. Miroir de `pastedName`.
    """
    comment = str(template.get("Cmt") or "").strip()
    if not comment:
        return "Pasted colony"
    if len(comment) > _PASTED_NAME_LENGTH:
        return comment[:_PASTED_NAME_LENGTH - 1] + "…"
    return comment


def _product_choices():
    """Les produits de la liste, « Nom  [Px] », par niveau puis par nom.

    Existe parce qu'une liste Tk ne sait pas grouper ses lignes : le niveau
    passe dans le libellé, comme dans la liste ① de Build.
    """
    labels, names = [], []
    for tier, products in plannable_products():
        for name in products:
            labels.append(f"{name}  [{tier}]")
            names.append(name)
    return labels, names


class PlannerScreen:
    """L'écran du rail : le formulaire en haut, le plan en dessous.

    Le formulaire ne se reconstruit que quand une ligne de produit s'ajoute ou
    s'en va — reconstruire une case pendant qu'on y tape lui volerait le
    curseur. Le plan, lui, se remet à jour à chaque changement, après un court
    délai, en gardant ses widgets d'un rendu à l'autre (`_keep`).
    """

    def __init__(self, app, parent):
        """Monte l'écran dans `parent` et dessine le plan du brouillon courant."""
        self.app = app
        self.parent = parent
        self._job = None
        self._status = ""
        # La ligne dont la boîte de collage est ouverte, par `stage.key`.
        self._pasting = None
        # Ce qu'un choix « Build or buy » a changé ailleurs : le brouillon
        # d'alors, et la phrase qui le dit.
        self._source_notice = None
        # Où se bâtissait un niveau avant d'être acheté : « Build » l'y remet.
        self._built = {}
        # Les planètes du dernier plan affiché.
        self._nearby = NearbyView("")
        # Les widgets du plan, gardés d'un rendu à l'autre (voir `_keep`).
        self._kept = {}
        self._live = set()
        self._renders = 0
        self._labels, self._names = _product_choices()
        self._build()
        self.refresh_now()

    # ── Le brouillon ────────────────────────────────────────────────────

    @property
    def draft(self):
        """Le brouillon du Planner, tenu par l'application."""
        return self.app._planner_draft

    def _set_draft(self, draft, rebuild_targets=False, delay=True):
        """Remplace le brouillon et redessine ce qui en dépend.

        `rebuild_targets` : une ligne est arrivée ou partie, le formulaire des
        produits se redessine. `delay` : une frappe attend que la suivante ne
        vienne pas avant de rebâtir le plan.
        """
        self.app._planner_draft = draft
        if rebuild_targets:
            self._render_targets()
        if delay:
            self._schedule_refresh()
        else:
            self.refresh_now()

    def _schedule_refresh(self):
        """Refait le plan après `_REFRESH_DELAY_MS`, la dernière demande gagnant."""
        if self._job is not None:
            try:
                self.parent.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.parent.after(_REFRESH_DELAY_MS, self.refresh_now)

    # ── Construction ───────────────────────────────────────────────────

    def _build(self):
        """La page défilable, son en-tête, le formulaire et la place du plan."""
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px

        host = tk.Frame(self.parent, bg=EVE["bg_deep"])
        host.pack(fill=tk.BOTH, expand=True)
        viewport = tk.Canvas(host, bg=EVE["bg_deep"], highlightthickness=0)
        bar = ttk.Scrollbar(host, orient=tk.VERTICAL, command=viewport.yview,
                            style="PI.Vertical.TScrollbar")
        viewport.configure(yscrollcommand=bar.set)
        viewport.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        body = tk.Frame(viewport, bg=EVE["bg_deep"])
        window_id = viewport.create_window((0, 0), window=body, anchor="nw")
        self.host, self.viewport, self.body, self._bar = host, viewport, body, bar

        def _fit(_event=None):
            """Recalcule la zone défilable ; la barre n'apparaît que si elle sert."""
            viewport.configure(scrollregion=viewport.bbox("all"))
            needed = body.winfo_reqheight() > viewport.winfo_height()
            if needed and not bar.winfo_manager():
                bar.pack(side=tk.RIGHT, fill=tk.Y)
            elif not needed and bar.winfo_manager():
                bar.pack_forget()
                viewport.yview_moveto(0)

        def _stretch(event):
            """Le contenu prend toute la largeur de la page."""
            viewport.itemconfigure(window_id, width=event.width)
            _fit()

        body.bind("<Configure>", _fit)
        viewport.bind("<Configure>", _stretch)
        # bind_all se déclenche pour toute l'application : le garde ne fait
        # défiler que lorsque le pointeur est au-dessus de cette page (même
        # piège que le panneau de Build, voir `_build_config_panel`).
        viewport.bind_all("<MouseWheel>", self._wheel, add="+")

        head = tk.Frame(body, bg=EVE["bg_deep"])
        head.pack(fill=tk.X, pady=(_px(4), 0))
        tk.Label(head, text="Planner", bg=EVE["bg_deep"], fg=EVE["fg_bright"],
                 font=("Segoe UI", _fs(13), "bold")).pack(side=tk.LEFT)
        tk.Label(body, text="What you want to make and how, and the planets it takes, "
                            "chain by chain. Each row is auto-generated unless you give it "
                            "one of your colonies of the same chain, from your library or "
                            "pasted.",
                 bg=EVE["bg_deep"], fg=EVE["fg_dim"], font=("Segoe UI", _fs(9)),
                 anchor=tk.W, justify=tk.LEFT, wraplength=_px(1100)).pack(
                     fill=tk.X, pady=(_px(2), _px(10)))

        card = self._card(body, "WHAT TO MAKE")
        self.targets_frame = tk.Frame(card, bg=EVE["bg_card"])
        self.targets_frame.pack(fill=tk.X)
        self._button(card, "Add a product", self._add_target).pack(
            anchor=tk.W, pady=(_px(6), _px(10)), ipadx=_px(8), ipady=_px(3))
        self._build_settings(card)
        self.source_box = tk.Frame(body, bg=EVE["bg_deep"])
        self.source_box.pack(fill=tk.X)
        self._build_nearby(self._card(body, "WHERE TO BUILD"))

        self.results = tk.Frame(body, bg=EVE["bg_deep"])
        self.results.pack(fill=tk.BOTH, expand=True, pady=(_px(10), 0))
        self._render_targets()

    def _keep(self, parent, key, make):
        """Le widget de ce nom sous `parent` : celui du rendu précédent, sinon un
        neuf. Sans nom (`key` None), toujours un neuf.

        Existe parce que le plan se redessine à chaque frappe et que créer un
        widget coûte 2 à 3 ms à Windows : tout refaire figeait l'écran 0,7 s sur
        un plan de P4. `refresh_now` détruit ce que le rendu n'a pas redemandé.
        """
        if key is None:
            return make()
        path = f"{parent}|{key}"
        widget = self._kept.get(path)
        if widget is None:
            widget = self._kept[path] = make()
        self._live.add(path)
        return widget

    @staticmethod
    def _pack(widget, **options):
        """Empile un widget gardé à la suite des autres : sans `in_`, Tk le
        laisserait à la place qu'il avait au rendu précédent.
        """
        widget.pack(in_=widget.master, **options)
        return widget

    def _frame(self, parent, key, bg_key="bg_card", border=None):
        """Un cadre, bordé de la couleur `border` si elle est donnée."""
        EVE = _pi().EVE
        frame = self._keep(parent, key, lambda: tk.Frame(parent))
        frame.config(bg=EVE[bg_key], highlightthickness=1 if border else 0,
                     highlightbackground=EVE[border or bg_key])
        return frame

    def _card(self, parent, title, key=None):
        """Une carte titrée, aux couleurs des cartes de l'écran JSON ; renvoie son intérieur."""
        _px = _pi()._px
        outer = self._pack(self._frame(parent, key, border="border"),
                           fill=tk.X, pady=(0, _px(10)))
        inner = self._pack(self._frame(outer, key and "inner"),
                           fill=tk.BOTH, expand=True, padx=_px(14), pady=_px(10))
        self._pack(self._label(inner, title, fg_key="accent_text", size=8, bold=True,
                               key=key and "title"), fill=tk.X, pady=(0, _px(8)))
        return inner

    def _button(self, parent, text, command, state=tk.NORMAL, key=None):
        """Un bouton plat aux couleurs du thème, celui des cartes de l'écran JSON.

        `command` passe par un attribut : redonnée à Tk à chaque rendu, chaque
        fonction y resterait enregistrée jusqu'à la destruction du bouton.
        """
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs

        def make():
            """Le bouton neuf, qui appelle toujours la dernière `command`."""
            button = tk.Button(parent, relief=tk.FLAT, cursor="hand2")
            button.config(command=lambda: button.action())
            return button

        button = self._keep(parent, key, make)
        button.action = command
        button.config(text=text, font=("Segoe UI", _fs(9)), bg=EVE["bg_input"],
                      fg=EVE["fg_bright"], activebackground=EVE["border_hi"],
                      activeforeground=EVE["fg_bright"], disabledforeground=EVE["fg_dim"],
                      state=state)
        return button

    def _label(self, parent, text, fg_key="fg", size=9, bold=False, wrap=0, bg_key="bg_card",
               family="Segoe UI", anchor=tk.W, key=None):
        """Un libellé aux couleurs du thème ; `wrap` en pixels déjà mis à l'échelle."""
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs
        label = self._keep(parent, key, lambda: tk.Label(parent))
        label.config(text=text, bg=EVE[bg_key], fg=EVE[fg_key], anchor=anchor,
                     justify=tk.LEFT, wraplength=wrap,
                     font=(family, _fs(size), "bold") if bold else (family, _fs(size)))
        return label

    def _combo(self, parent, values, width, command, key=None):
        """Une liste déroulante en lecture seule dont la molette fait défiler la page.

        Une `ttk.Combobox` change de valeur sous la molette : dans une page qui
        défile, la survoler en descendant changerait le type de planète d'une
        étape. La molette est donc détournée vers la page, avant la classe.
        `command` passe par un attribut, comme pour `_button`.
        """
        def make():
            """La liste neuve, qui appelle toujours la dernière `command`."""
            combo = ttk.Combobox(parent, state="readonly", font=("Segoe UI", _pi()._fs(9)))
            combo.bind("<<ComboboxSelected>>", lambda _e: combo.action(combo.get()))
            combo.bind("<MouseWheel>", self._wheel_break)
            return combo

        combo = self._keep(parent, key, make)
        combo.action = command
        combo.config(values=values, width=width)
        return combo

    def _check(self, parent, text, checked, command, key):
        """Une case à cocher gardée d'un rendu à l'autre ; `command(cochée)` au clic."""
        def make():
            """La case neuve, qui appelle toujours la dernière `command`."""
            var = tk.BooleanVar(parent)
            box = ttk.Checkbutton(parent, style="Card.TCheckbutton", variable=var)
            box.var = var
            box.config(command=lambda: box.action(var.get()))
            # Une case neuve de ttk naît « à demi cochée ».
            box.state(["!alternate"])
            return box

        box = self._keep(parent, key, make)
        box.action = command
        box.config(text=text)
        box.var.set(checked)
        return box

    def _segment(self, parent, text, chosen, command, key):
        """Un choix d'une rangée où un seul est allumé, comme le niveau CC de Build."""
        EVE = _pi().EVE
        button = self._button(parent, text, command, key=key)
        button.config(bg=EVE["accent"] if chosen else EVE["bg_input"],
                      fg=EVE["bg_deep"] if chosen else EVE["fg"])
        button.chosen = chosen
        return button

    def _entry(self, parent, value, width, command):
        """Une case numérique ; `command(texte)` à chaque frappe."""
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs
        var = tk.StringVar(value=value)
        entry = tk.Entry(parent, textvariable=var, width=width, bg=EVE["bg_input"],
                         fg=EVE["fg_bright"], insertbackground=EVE["accent"],
                         relief=tk.FLAT, font=("Consolas", _fs(10)), justify=tk.RIGHT)
        entry.bind("<KeyRelease>", lambda _e: command(var.get()))
        entry.var = var
        return entry

    def _build_settings(self, card):
        """Le command center, la taxe et les planètes par personnage, sur une rangée."""
        PI = _pi()
        _px = PI._px
        draft = self.draft
        row = tk.Frame(card, bg=PI.EVE["bg_card"])
        row.pack(fill=tk.X)

        def field(column, title):
            """Une colonne de la rangée : son titre, et le cadre qui reçoit le contrôle."""
            cell = tk.Frame(row, bg=PI.EVE["bg_card"])
            cell.grid(row=0, column=column, sticky="nw", padx=(0, _px(18)))
            self._label(cell, title, fg_key="fg_dim").pack(anchor=tk.W)
            return cell

        cc = field(0, "Command centre")
        self.cc_combo = self._combo(cc, [f"Level {level}" for level in _COMMAND_CENTRE_LEVELS],
                                    9, self._pick_level)
        self.cc_combo.set(f"Level {draft.command_center_level}")
        self.cc_combo.pack(anchor=tk.W, pady=(_px(2), 0))

        tax_cell = field(1, "Customs tax (%)")
        self.tax_entry = self._entry(tax_cell, shown(draft.tax_rate_percent), 7,
                                     self._type_tax)
        self.tax_entry.pack(anchor=tk.W, pady=(_px(2), 0))
        self.tax_note = self._label(tax_cell, "", fg_key="orange", size=8, wrap=_px(220))

        per = field(2, "Planets per character")
        self.per_combo = self._combo(per, [str(count) for count in _PLANETS_PER_CHARACTER],
                                     4, self._pick_per_character)
        self.per_combo.set(str(draft.planets_per_character))
        self.per_combo.pack(anchor=tk.W, pady=(_px(2), 0))
        self._sync_setting_notes()

    def _render_targets(self):
        """Une rangée par produit demandé : la liste, le débit, Remove, l'alerte."""
        PI = _pi()
        EVE, _px = PI.EVE, PI._px
        for child in self.targets_frame.winfo_children():
            child.destroy()
        self._target_alerts = []
        targets = self.draft.targets
        for index, target in enumerate(targets):
            line = tk.Frame(self.targets_frame, bg=EVE["bg_card"])
            line.pack(fill=tk.X, pady=(0, _px(4)))
            self._label(line, "Product", fg_key="fg_dim").grid(row=0, column=0, sticky="w")
            combo = self._combo(line, [_CHOOSE_PRODUCT] + self._labels, 34,
                                lambda label, i=index: self._pick_product(i, label))
            combo.set(self._label_for(target.product_name))
            combo.grid(row=1, column=0, sticky="w", padx=(0, _px(14)))
            self._label(line, "Units per hour", fg_key="fg_dim").grid(row=0, column=1,
                                                                      sticky="w")
            entry = self._entry(line, shown(target.per_hour), 9,
                                lambda text, i=index: self._type_rate(i, text))
            entry.grid(row=1, column=1, sticky="w", padx=(0, _px(14)))
            remove = self._button(line, "Remove", lambda i=index: self._remove_target(i),
                                  state=tk.DISABLED if len(targets) == 1 else tk.NORMAL)
            remove.grid(row=1, column=2, sticky="w", ipadx=_px(6))
            alert = self._label(line, "", fg_key="orange", size=8)
            alert.grid(row=2, column=0, columnspan=3, sticky="w")
            self._target_alerts.append(alert)
            self._sync_target_alert(index)

    def _label_for(self, product_name):
        """Le libellé de la liste pour un produit, ou l'invite sans produit."""
        if product_name in self._names:
            return self._labels[self._names.index(product_name)]
        return _CHOOSE_PRODUCT

    # ── Ce que l'utilisateur change ───────────────────────────────────────

    def _pick_product(self, index, label):
        """Le produit d'une ligne ; l'invite ne change rien."""
        if label not in self._labels:
            return
        name = self._names[self._labels.index(label)]
        target = self.draft.targets[index]
        self._set_draft(with_target(self.draft, index, PlanTarget(name, target.per_hour)),
                        delay=False)

    def _type_rate(self, index, text):
        """Le débit d'une ligne, lu à chaque frappe ; l'alerte suit tout de suite."""
        target = self.draft.targets[index]
        self.app._planner_draft = with_target(self.draft, index,
                                              PlanTarget(target.product_name, number_from(text)))
        self._sync_target_alert(index)
        self._schedule_refresh()

    def _sync_target_alert(self, index):
        """L'alerte sous une ligne dont le débit n'est pas au-dessus de 0."""
        try:
            alert = self._target_alerts[index]
        except (AttributeError, IndexError):
            return
        problem = target_problem(self.draft.targets[index])
        alert.config(text=problem or "")

    def _add_target(self):
        """Une ligne de plus, sans produit, à 1/h : celle d'un Planner neuf."""
        draft = self.draft
        self._set_draft(replace(draft, targets=draft.targets + (PlanTarget(None, 1),)),
                        rebuild_targets=True, delay=False)

    def _remove_target(self, index):
        """Retire une ligne ; la dernière reste, faute de quoi rien ne se planifie."""
        draft = self.draft
        if len(draft.targets) <= 1:
            return
        targets = tuple(t for position, t in enumerate(draft.targets) if position != index)
        self._set_draft(replace(draft, targets=targets), rebuild_targets=True, delay=False)

    def _pick_source(self, tier, source):
        """Le niveau entier se bâtit sur ses planètes, sur celles qui s'en servent,
        ou s'achète.
        """
        self._apply_source(with_tier_source(self.draft, self._plan, tier, source), tier)

    def _buy_tier(self, choice):
        """Achète le niveau, et retient où il se bâtissait."""
        if choice.source != "buy":
            self._built[choice.tier] = choice.source
        self._pick_source(choice.tier, "buy")

    def _build_tier(self, choice):
        """Bâtit le niveau là où il l'était avant d'être acheté."""
        if choice.source == "buy":
            self._pick_source(choice.tier, self._built.get(choice.tier, "own"))

    def _tick_product(self, product_name, buy):
        """Achète ou fabrique un seul produit."""
        self._apply_source(with_product_bought(self.draft, self._plan, product_name, buy), None)

    def _apply_source(self, draft, chosen):
        """Applique un clic, et retient ce qu'il a changé ailleurs.

        Existe pour qu'un autre niveau et le gabarit d'une ligne ne changent
        jamais en silence : la phrase reste sous les choix tant que le brouillon
        n'a pas rechangé. Miroir de `apply` dans `SourcePanel`.
        """
        lines = tier_changes(self.draft, draft, chosen)
        reset = [name for name in self.draft.groups if name not in draft.groups]
        if reset:
            lines.append("Back to an auto-generated colony, yours gets its P0 the other "
                         f"way: {', '.join(reset)}.")
        self._source_notice = (draft, " ".join(lines)) if lines else None
        self._set_draft(draft, delay=False)

    def _pick_level(self, label):
        """Le niveau du command center de chaque colonie du plan."""
        try:
            level = int(label.split()[-1])
        except (ValueError, IndexError):
            return
        self._set_draft(replace(self.draft, command_center_level=level), delay=False)

    def _type_yield(self, text):
        """Le rendement par tête, lu à chaque frappe ; l'alerte vient avec le plan."""
        self.app._planner_draft = replace(self.draft, yield_per_head=number_from(text))
        self._schedule_refresh()

    def _type_tax(self, text):
        """Le taux de douane, lu à chaque frappe."""
        self.app._planner_draft = replace(self.draft, tax_rate_percent=number_from(text))
        self._sync_setting_notes()
        self._schedule_refresh()

    def _pick_per_character(self, label):
        """Combien de planètes un personnage tient."""
        try:
            count = int(label)
        except ValueError:
            return
        self._set_draft(replace(self.draft, planets_per_character=count), delay=False)

    def _sync_setting_notes(self):
        """L'alerte sous la taxe."""
        _px = _pi()._px
        tax = tax_rate_problem(self.draft.tax_rate_percent)
        if tax is None:
            self.tax_note.pack_forget()
        else:
            self.tax_note.config(text=tax)
            self.tax_note.pack(anchor=tk.W, pady=(_px(2), 0))

    # ── Où bâtir ────────────────────────────────────────────────────────

    def _build_nearby(self, card):
        """La case, le système de départ et la distance.

        Existe pour l'idée de JF : donner son système une fois et voir où bâtir
        tout le plan. Le reste de la carte ne s'affiche que la case cochée, et
        l'univers ne se lit qu'à ce moment-là. Miroir de `NearbyPanel`.
        """
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        near = self.draft.nearby
        self.nearby_on = tk.BooleanVar(value=near.enabled)
        ttk.Checkbutton(card, text="Find planets near a start system", style="Card.TCheckbutton",
                        variable=self.nearby_on, command=self._toggle_nearby).pack(anchor=tk.W)

        self.nearby_box = tk.Frame(card, bg=EVE["bg_card"])
        row = tk.Frame(self.nearby_box, bg=EVE["bg_card"])
        row.pack(fill=tk.X, pady=(_px(6), 0))

        cell = tk.Frame(row, bg=EVE["bg_card"])
        cell.pack(side=tk.LEFT, padx=(0, _px(18)))
        self._label(cell, "Start system", fg_key="fg_dim").pack(anchor=tk.W)
        self.system_var = tk.StringVar(value=near.system_name)
        self.system_entry = tk.Entry(
            cell, textvariable=self.system_var, width=20, bg=EVE["bg_input"],
            fg=EVE["fg_bright"], insertbackground=EVE["accent"], relief=tk.FLAT,
            font=("Segoe UI", _fs(10)))
        self.system_entry.pack(anchor=tk.W, pady=(_px(2), 0))
        self.suggestions = SystemSuggestions(
            self.system_entry, self.system_var, self.host, self._suggest_systems,
            on_pick=lambda _name: self._search(delay=False))
        self.system_entry.bind("<KeyRelease>", lambda _e: self._search(), add="+")
        self.system_entry.bind("<Return>", lambda _e: (self.suggestions.hide(),
                                                       self.refresh_now()))

        cell = tk.Frame(row, bg=EVE["bg_card"])
        cell.pack(side=tk.LEFT, padx=(0, _px(18)))
        self._label(cell, "Jumps", fg_key="fg_dim").pack(anchor=tk.W)
        self.jumps_combo = self._combo(
            cell, [str(jumps) for jumps in range(MIN_JUMPS, MAX_JUMPS + 1)], 4,
            lambda _value: self._search(delay=False))
        self.jumps_combo.set(shown(near.jumps))
        self.jumps_combo.pack(anchor=tk.W, pady=(_px(2), 0))

        self.high_sec_var = tk.BooleanVar(value=near.high_sec_only)
        ttk.Checkbutton(row, text="High-sec only", style="Card.TCheckbutton",
                        variable=self.high_sec_var,
                        command=lambda: self._search(delay=False)).pack(
                            side=tk.LEFT, anchor=tk.S)

        self.nearby_status = self._label(self.nearby_box, "", wrap=_px(1100))
        self.nearby_status.pack(fill=tk.X, pady=(_px(6), 0))
        self._label(self.nearby_box, "The nearest planets that can hold each colony. How rich "
                                     "they are is not in the game's public data: check in game "
                                     "before you settle.",
                    fg_key="fg_dim", size=8, wrap=_px(1100)).pack(fill=tk.X, pady=(_px(2), 0))
        if near.enabled:
            self.nearby_box.pack(fill=tk.X)

    def _suggest_systems(self, query):
        """Les noms à proposer sous la case ; aucun si l'univers ne s'ouvre pas."""
        universe = _pi()._offline_universe()
        return [] if universe is None else universe.suggest(query)

    def _toggle_nearby(self):
        """Ouvre ou ferme la recherche. À la première ouverture, le départ est
        celui de la dernière recherche du Scout.
        """
        near = replace(self.draft.nearby, enabled=self.nearby_on.get())
        if near.enabled:
            if not near.system_name:
                config = _pi()._load_window_config()
                near = replace(near, system_name=config.get("scanner_last_system", "Jita"),
                               jumps=config.get("scanner_last_jumps", 3))
                self.system_var.set(near.system_name)
                self.jumps_combo.set(shown(near.jumps))
            self.nearby_box.pack(fill=tk.X)
        else:
            self.suggestions.hide()
            self.nearby_box.pack_forget()
        self._set_draft(replace(self.draft, nearby=near), delay=False)

    def _search(self, delay=True):
        """Relit la carte. Un départ qui existe devient aussi celui du Scout, pour
        ne pas retaper son système d'un écran à l'autre.
        """
        old = self.draft.nearby
        near = replace(old, system_name=self.system_var.get(),
                       jumps=number_from(self.jumps_combo.get()),
                       high_sec_only=self.high_sec_var.get())
        if shown(near.jumps) == shown(old.jumps) and replace(near, jumps=old.jumps) == old:
            return
        self._set_draft(replace(self.draft, nearby=near), delay=delay)
        PI = _pi()
        universe = PI._offline_universe()
        if (universe is not None and jumps_problem(near.jumps) is None
                and universe.resolve(near.system_name) is not None):
            PI._update_window_config("scanner_last_system", near.system_name.strip())
            PI._update_window_config("scanner_last_jumps", int(near.jumps))

    def _find_nearby(self, draft, plan):
        """Les planètes du plan, et la phrase du panneau."""
        if not draft.nearby.enabled:
            return NearbyView("")
        PI = _pi()
        universe = PI._offline_universe()
        view = (NearbyView("The local universe could not be opened. Restart the tool.", "error")
                if universe is None else nearby_planets(universe, draft, plan))
        color = {"error": "red_text", "warning": "orange"}.get(view.tone, "fg")
        self.nearby_status.config(text=view.text, fg=PI.EVE[color])
        return view

    # ── Le plan ─────────────────────────────────────────────────────────

    def refresh_now(self):
        """Refait le plan du brouillon et met à jour tout ce qui en dépend."""
        self._job = None
        try:
            if not self.results.winfo_exists():
                return
        except tk.TclError:
            return
        draft = self.draft
        plan = build_plan(draft)
        self._plan = plan
        self._nearby = self._find_nearby(draft, plan)
        self._live = set()
        self._render_sources(draft, plan)
        self._render_plan(draft, plan)
        for path in self._kept.keys() - self._live:
            # Détruire un cadre emporte ses enfants ; les redétruire ne fait rien.
            self._kept.pop(path).destroy()

    def _yield_field(self, strip, draft, extracts):
        """Le rendement par tête, à droite des boutons du P0.

        Existe parce que JF le veut là où il choisit d'extraire : il ne sert
        qu'à ça, alors il se grise quand tout le P0 s'achète, et dit pourquoi.
        Une valeur refusée reste modifiable même alors : elle bloque tout le
        plan. Miroir de `YieldField`.
        """
        PI = _pi()
        EVE, _px = PI.EVE, PI._px
        value = draft.yield_per_head
        problem = yield_problem(value)
        box = self._pack(self._frame(strip, "yield"), side=tk.LEFT, padx=(_px(12), 0))
        live = extracts or problem is not None
        title = self._pack(self._label(box, "Yield per head per hour", fg_key="fg_dim",
                                       key="title"), side=tk.LEFT)
        if not live:
            title.config(fg=_GREYED)
        entry = self._keep(box, "entry",
                           lambda: self._entry(box, shown(value), 9, self._type_yield))
        # Ce qui se tape reste tel quel ; seule une valeur venue d'ailleurs s'écrit.
        if shown(number_from(entry.var.get())) != shown(value):
            entry.var.set(shown(value))
        entry.config(state=tk.NORMAL if live else tk.DISABLED,
                     disabledbackground=EVE["bg_deep"], disabledforeground=_GREYED)
        self._pack(entry, side=tk.LEFT, padx=_px(8), ipady=_px(2))
        note = ("An assumption, not a measurement — check it against your own planets."
                if extracts else "Not used: every P0 is bought.")
        self._pack(self._label(box, problem or note, size=8, wrap=_px(260), key="note",
                               fg_key="fg_dim" if problem is None else "orange"),
                   side=tk.LEFT)

    def _render_sources(self, draft, plan):
        """La carte « Build or buy » : par niveau, d'où il vient, puis une case par
        produit.

        Existe parce que JF veut choisir ce qu'il achète et ce qu'il bâtit, pas
        une route qui commence par une extraction qu'il ne fera pas. Deux
        boutons, et où bâtir en petites cases à côté : c'est sa mise en page.
        Miroir de `SourcePanel`.
        """
        _px = _pi()._px
        wrap = _px(1100)
        choices = tier_choices(draft, plan)
        card = self._card(self.source_box, "BUILD OR BUY", key="sources")
        self._pack(self._label(
            card, "Pick what you build and what you buy, or tick single products to buy "
                  "only those. What you buy goes on the To buy list." if choices else
                  "Choose a product above, then pick what you build and what you buy.",
            fg_key="fg_dim", size=8, wrap=wrap, key="lede"), fill=tk.X, pady=(0, _px(6)))
        if not choices:
            return
        table = self._pack(self._frame(card, "tiers"), fill=tk.X)
        span = _BOXES_PER_ROW + 1
        row = 0
        for choice in choices:
            tier = choice.tier
            self._label(table, tier, fg_key="fg_bright", size=10, bold=True,
                        key=f"tier {tier}").grid(row=row, column=0, sticky="w",
                                                 padx=(0, _px(14)), pady=(_px(6), _px(2)))
            if not choice.used:
                self._label(table, f"Not needed: nothing you build uses {tier}.",
                            fg_key="fg_dim", key=f"unused {tier}").grid(
                                row=row, column=1, columnspan=span, sticky="w",
                                pady=(_px(6), _px(2)))
                row += 1
                continue
            strip = self._frame(table, f"strip {tier}")
            strip.grid(row=row, column=1, columnspan=span, sticky="w", pady=(_px(6), _px(2)))
            bought = choice.source == "buy"
            for text, lit, command in (
                    ("Extract" if tier == "P0" else "Build", not bought,
                     lambda c=choice: self._build_tier(c)),
                    ("Buy", bought, lambda c=choice: self._buy_tier(c))):
                self._pack(self._segment(strip, text, lit, command,
                                         key="buy" if text == "Buy" else "build"),
                           side=tk.LEFT, padx=(0, _px(4)), ipadx=_px(14), ipady=_px(2))
            if tier == "P0":
                self._yield_field(strip, draft, extracts=not bought)
            if not bought and "shared" in choice.options:
                # L'une ou l'autre : décocher la case cochée coche l'autre.
                other = "shared" if choice.source == "own" else "own"
                for source, text in (("own", "Separate planets"),
                                     ("shared", f"Same planet as the {choice.shared_with}")):
                    self._pack(self._check(
                        strip, text, choice.source == source,
                        lambda _ticked, t=tier, s=other: self._pick_source(t, s), key=source),
                        side=tk.LEFT, padx=(_px(12), 0))
            row += 1
            if choice.products:
                self._label(table, "Buy:", fg_key="fg_dim", key=f"buy {tier}").grid(
                    row=row, column=1, sticky="w", padx=(0, _px(10)))
            for index, product in enumerate(choice.products):
                name = product.product_name
                self._check(table, name, product.bought,
                            lambda buy, n=name: self._tick_product(n, buy), key=name).grid(
                                row=row + index // _BOXES_PER_ROW,
                                column=2 + index % _BOXES_PER_ROW, sticky="w",
                                padx=(0, _px(14)), pady=_px(2))
            row += math.ceil(len(choice.products) / _BOXES_PER_ROW)
            if choice.note is not None:
                self._label(table, choice.note, fg_key="fg_dim", size=8, wrap=wrap,
                            key=f"note {tier}").grid(row=row, column=1, columnspan=span,
                                                     sticky="w")
                row += 1
        notice = self._source_notice
        if notice is not None and notice[0] is draft:
            self._pack(self._label(card, notice[1], fg_key="orange", wrap=wrap, key="notice"),
                       fill=tk.X, pady=(_px(6), 0))

    def _buy_list(self, parent, needs):
        """La liste d'achats : combien de chaque produit coché, et son volume.

        Existe parce qu'un produit acheté quitte les tables de planètes : sans
        elle, on ne saurait ni quoi acheter ni quoi transporter. Aucun prix : le
        Planner n'en cherche pas. Miroir de `BuyList`.
        """
        if not needs:
            return
        _px = _pi()._px
        card = self._card(parent, "TO BUY", key="to buy")
        table = self._pack(self._frame(card, "table"), fill=tk.X)
        table.columnconfigure(0, weight=1)
        heads = ("Product", "Tier", "Needed", "Units per day", "m³ per day")
        for column, text in enumerate(heads):
            self._label(table, text, fg_key="fg_dim", size=8, bold=True, key=f"head{column}",
                        anchor=tk.W if column < 2 else tk.E).grid(
                            row=0, column=column, sticky="ew", padx=(0, _px(24)),
                            pady=(0, _px(4)))
        for row, need in enumerate(needs, start=1):
            name = need.product_name
            self._label(table, name, fg_key="fg_bright", size=10, bold=True,
                        key=f"name {name}").grid(row=row, column=0, sticky="w")
            self._label(table, need.tier, key=f"tier {name}").grid(row=row, column=1, sticky="w")
            for column, text in ((2, f"{rate(need.per_hour)}/h"),
                                 (3, rate(need.per_hour * HOURS_PER_DAY)),
                                 (4, rate(need.m3_per_hour * HOURS_PER_DAY))):
                self._number(table, f"{column} {name}", text, bold=column == 3).grid(
                    row=row, column=column, sticky="e", padx=(0, _px(24)), pady=_px(1))
        row = len(needs) + 1
        line = self._frame(table, "line", bg_key="border")
        line.config(height=1)
        line.grid(row=row, column=0, columnspan=len(heads), sticky="ew", pady=(_px(4), _px(4)))
        self._label(table, "Total to haul", fg_key="fg_bright", bold=True, key="total").grid(
            row=row + 1, column=0, sticky="w")
        volume = sum(need.m3_per_hour for need in needs)
        self._number(table, "total m3", rate(volume * HOURS_PER_DAY), bold=True).grid(
            row=row + 1, column=4, sticky="e", padx=(0, _px(24)))

    def _render_plan(self, draft, plan):
        """Les problèmes, le résumé, les notes, puis une table par sorte de planète."""
        _px = _pi()._px
        out = self.results
        wrap = _px(1100)

        if plan.problems:
            box = self._pack(self._frame(out, "problems", border="orange"),
                             fill=tk.X, pady=(0, _px(10)))
            head = ("Nothing can be planned yet:" if not plan.stages
                    else "This plan is incomplete — these planets cannot be built:")
            self._pack(self._label(box, head, fg_key="orange", bold=True, wrap=wrap, key="head"),
                       fill=tk.X, padx=_px(12), pady=(_px(8), _px(2)))
            for index, problem in enumerate(plan.problems):
                last = index == len(plan.problems) - 1
                self._pack(self._label(box, f"•  {problem}", wrap=wrap, key=index),
                           fill=tk.X, padx=_px(12), pady=(0, _px(6) if last else 0))

        if not plan.stages:
            if not plan.problems:
                self._pack(self._label(out, "Choose a product to see the planets it takes.",
                                       fg_key="fg_dim", bg_key="bg_deep", key="empty"),
                           fill=tk.X)
            return

        tax_issue = tax_rate_problem(draft.tax_rate_percent)
        tax = (None if tax_issue is not None
               else customs_tax_per_hour(plan.exports, plan.imports, draft.tax_rate_percent))
        stats = self._pack(self._frame(out, "stats", bg_key="bg_deep"),
                           fill=tk.X, pady=(0, _px(8)))
        for index, (value, label) in enumerate((
                (whole(plan.total_planets), "planets"),
                (whole(plan.extraction_planets), "extraction planets"),
                (whole(plan.factory_planets), "factory planets"),
                (whole(plan.characters),
                 f"characters at {draft.planets_per_character} planets each"),
                ("—" if tax is None else f"{whole(tax.total_per_hour)} ISK",
                 "customs tax per hour"),
                ("—" if tax is None else f"{whole(tax.total_per_hour * HOURS_PER_MONTH)} ISK",
                 "customs tax per month"))):
            cell = self._pack(self._frame(stats, index, border="border"), side=tk.LEFT,
                              padx=(0, _px(8)), ipadx=_px(12), ipady=_px(4))
            self._pack(self._label(cell, value, fg_key="fg_bright", size=14, bold=True,
                                   key="value"), anchor=tk.W, padx=_px(10))
            self._pack(self._label(cell, label, fg_key="fg_dim", size=8, key="label"),
                       anchor=tk.W, padx=_px(10))

        def note(key, text, fg_key="fg_dim"):
            """Une ligne de petit texte sous le résumé."""
            return self._pack(self._label(out, text, fg_key=fg_key, size=8, wrap=wrap,
                                          bg_key="bg_deep", key=key), fill=tk.X)

        if tax is not None:
            note("tax", f"Customs tax at {rate(draft.tax_rate_percent)}%: "
                        f"{whole(tax.export_per_hour)} ISK/h on exports, "
                        f"{whole(tax.import_per_hour)} ISK/h on imports, charged on "
                        f"the game's fixed value per tier. A month is "
                        f"{HOURS_PER_MONTH} hours.")
        note("how", f"Each planet is the colony Build generates at command centre "
                    f"level {draft.command_center_level} on a "
                    f"{PLANNER_RADIUS_KM:,} km planet. Planets needed are exact; the "
                    f"count to build rounds each kind up."
                    + ("" if self._nearby.placement is None else
                       " Each planet named below has its own colony, at its real size."))
        self._buy_list(out, [need for need in plan.needs if need.bought])
        self.status_label = note("status", self._status, fg_key="accent_text")
        self.status_label.pack(pady=(_px(2), _px(8)))

        # Une section par chaîne, l'extraction d'abord et le P4 en dernier : c'est
        # l'ordre où JF pose ses planètes. Le plan, lui, descend du P4.
        sections = {}
        for stage in plan.stages:
            sections.setdefault(stage.chain_name, []).append(stage)
        library = self._library_entries()
        for chain_name, stages in reversed(sections.items()):
            self._chain_section(out, chain_name, stages, draft, library)

    def _library_entries(self):
        """Les colonies de la bibliothèque, (nom, gabarit), lues une fois par rendu.

        Existe parce que chaque ligne filtre la même bibliothèque : la relire par
        ligne relirait chaque fichier autant de fois qu'il y a de lignes.
        """
        try:
            cards = self.app._read_library()
        except (AttributeError, OSError):
            return []
        return [(card["name"], card["template"]) for card in cards
                if isinstance(card.get("template"), dict)]

    def _chain_section(self, parent, chain_name, stages, draft, library):
        """Une section du plan : toutes les lignes d'une même chaîne, une par
        produit, chacune avec son gabarit, et leur total.

        Existe parce que JF lit son plan chaîne par chaîne (P0 → P1, P1 → P2,
        P2 → P3, P3 → P4). Chaque ligne prend la colonie auto-générée, une
        colonie de sa bibliothèque ou une colonie collée — toujours de la chaîne
        de la section. Miroir de `ChainSection` (outil web, 2026-11-19).
        """
        _px = _pi()._px
        card = self._card(parent, chain_name.upper(), key=chain_name)
        table = self._pack(self._frame(card, "table"), fill=tk.X)
        table.columnconfigure(0, weight=1)
        heads = ("Makes", "Planet", "Each planet", "Needed", "Planets needed", "Build",
                 "Template")
        for column, text in enumerate(heads):
            self._label(table, text, fg_key="fg_dim", size=8, bold=True, key=f"head{column}",
                        anchor=tk.W if column < 2 or column == 6 else tk.E).grid(
                            row=0, column=column, sticky="ew", padx=(0, _px(14)),
                            pady=(0, _px(4)))

        row = 1
        for stage in stages:
            places = self._places_of(stage)
            self._stage_row(table, row, stage, draft, library, places)
            row += 1
            if places is not None:
                self._places_row(table, row, stage, places)
                row += 1
            if self._pasting == stage.key:
                self._paste_row(table, row, stage, draft)
                row += 1

        built = [stage for stage in stages if stage.problem is None]
        exact = sum(stage.planets_exact for stage in built)
        build = sum(stage.planets for stage in built)
        line = self._frame(table, "line", bg_key="border")
        line.config(height=1)
        line.grid(row=row, column=0, columnspan=len(heads), sticky="ew",
                  pady=(_px(4), _px(4)))
        row += 1
        self._label(table, "Total", fg_key="fg_bright", bold=True, key="total").grid(
            row=row, column=0, sticky="w", padx=(0, _px(14)))
        self._number(table, "total exact", fixed2(exact)).grid(
            row=row, column=4, sticky="e", padx=(0, _px(14)))
        self._number(table, "total build", whole(build), bold=True).grid(
            row=row, column=5, sticky="e", padx=(0, _px(14)))

    def _number(self, table, key, text, bold=False):
        """Un nombre d'une table, aligné à droite."""
        return self._label(table, text, fg_key="fg_bright" if bold else "fg", size=10,
                           bold=bold, family="Consolas", anchor=tk.E, key=key)

    def _places_of(self, stage):
        """Les planètes trouvées pour cette ligne, ou None quand rien n'est cherché."""
        placement = self._nearby.placement
        if placement is None or not stage.groups:
            return None
        return placement.rows.get(row_key(stage, stage.groups[0]))

    def _places_row(self, table, row, stage, places):
        """Les planètes nommées d'une ligne, chacune avec sa colonie.

        Existe parce que les colonies d'une même ligne peuvent tomber sur des
        types et des tailles différents : le gabarit à copier est celui de la
        planète, pas celui de la ligne. Un seul `Text` plutôt qu'un cadre et deux
        boutons par planète : un grand plan en nomme 500. Miroir de
        `PlacedPlanets`.
        """
        _px = _pi()._px
        group = stage.groups[0]
        live = group.source == "live"
        box = self._keep(table, f"{stage.key}/places", lambda: self._places_box(table))
        box.config(state=tk.NORMAL)
        box.delete("1.0", tk.END)
        box.actions = {}

        lines = 0
        for index, placed in enumerate(places.planets):
            planet = placed.planet
            if lines:
                box.insert(tk.END, "\n")
            lines += 1
            if live:
                for action, text in ((self._copy, "Copy JSON"), (self._open, "Open in Build")):
                    tag = f"{text}{index}"
                    box.insert(tk.END, text, ("link", tag), "    ")
                    box.actions[tag] = (lambda act=action, p=planet, i=index:
                                        self._mark_copied(box, i, act(stage, group, p)))
            box.insert(tk.END, planet.name, "name")
            if placed.colonies > 1:
                box.insert(tk.END, f"  {placed.colonies} colonies", "count")
            box.insert(tk.END, "  " + " · ".join((
                planet.planet_type,
                "—" if planet.radius_km is None else f"{int(planet.radius_km):,} km",
                "—" if planet.security is None else f"{planet.security:.2f}",
                "start system" if planet.jumps == 0 else jump_count(planet.jumps))))
            if placed.shared_by > 1:
                box.insert(tk.END, f"  Shared by {placed.shared_by} characters")
            box.mark_set(f"end{index}", "end-1c")
            box.mark_gravity(f"end{index}", tk.LEFT)
            if placed.warning is not None:
                box.insert(tk.END, f"\n    {placed.warning}", "warning")
                lines += 1
        if places.missing:
            box.insert(tk.END, ("\n" if lines else "")
                       + missing_text(places, int(self.draft.nearby.jumps)), "warning")
            lines += 1
        box.config(height=lines, state=tk.DISABLED)
        box.grid(row=row, column=0, columnspan=7, sticky="ew", padx=(_px(12), 0),
                 pady=(0, _px(8)))

    def _places_box(self, table):
        """La liste vide des planètes d'une ligne, ses couleurs et ses liens.

        Un seul lien Tk pour toute la liste : l'étiquette sous le pointeur dit
        quelle planète et quelle action (`box.actions`).
        """
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs
        box = tk.Text(table, bg=EVE["bg_card"], fg=EVE["fg_dim"], relief=tk.FLAT, bd=0,
                      highlightthickness=0, font=("Segoe UI", _fs(9)), wrap=tk.NONE,
                      cursor="arrow", takefocus=False)
        box.tag_configure("name", foreground=EVE["fg_bright"],
                          font=("Segoe UI", _fs(9), "bold"))
        box.tag_configure("count", foreground=EVE["fg"])
        box.tag_configure("warning", foreground=EVE["orange"])
        box.tag_configure("problem", foreground=EVE["red_text"])
        box.tag_configure("link", foreground=EVE["accent_text"], underline=True)
        box.tag_bind("link", "<Enter>", lambda _e: box.config(cursor="hand2"))
        box.tag_bind("link", "<Leave>", lambda _e: box.config(cursor="arrow"))

        def click(event):
            """Lance l'action du lien cliqué."""
            for tag in box.tag_names(f"@{event.x},{event.y}"):
                if tag in box.actions:
                    box.actions[tag]()
                    return

        box.tag_bind("link", "<Button-1>", click)
        box.bind("<MouseWheel>", self._wheel_break)
        return box

    @staticmethod
    def _mark_copied(box, index, outcome):
        """Écrit le résultat d'une copie sur la planète même : la liste est longue
        et le message du haut de l'écran serait hors de vue.

        `outcome` : « » une fois copié, la raison d'un échec, ou None pour un
        clic qui n'est pas une copie.
        """
        if outcome is None:
            return
        box.config(state=tk.NORMAL)
        previous = box.tag_ranges("outcome")
        if previous:
            box.delete(*previous)
        box.insert(f"end{index}", f"  {outcome or 'Copied'}",
                   ("outcome", "problem" if outcome else "count"))
        box.config(state=tk.DISABLED)

    def _stage_row(self, table, row, stage, draft, library, places):
        """Une ligne du plan : ce qu'elle fait, où, combien, et son gabarit.

        Le menu Template n'offre que les colonies de la bibliothèque qui tournent
        la chaîne de la ligne (`row_template_problem`) ; une colonie choisie puis
        supprimée de la bibliothèque reste nommée telle qu'elle est comptée.
        """
        _px = _pi()._px
        pady = (_px(3), _px(3))
        own = (draft.groups or {}).get(stage.product_name) or ()
        group = stage.groups[0] if stage.groups else None
        live = group is not None and group.source == "live"

        makes = self._frame(table, f"{stage.key}/makes")
        makes.grid(row=row, column=0, sticky="nw", padx=(0, _px(14)), pady=pady)
        self._pack(self._label(makes, stage.product_name, fg_key="fg_bright", bold=True,
                               key="name"), anchor=tk.W)
        also = ", ".join(f"{rate(per_hour)} {name}/h"
                         for name, per_hour in stage.surplus_per_hour.items())
        for key, text, fg_key in (
                ("note", stage.note, "fg_dim"),
                ("also", also and f"Also makes {also} that nothing in this plan uses.", "fg_dim"),
                ("problem", stage.problem or (group and group.problem), "red_text")):
            if text:
                self._pack(self._label(makes, text, fg_key=fg_key, size=8, wrap=_px(360),
                                       key=key), anchor=tk.W)

        any_type = [_ANY_TYPE] if draft.nearby.enabled else []
        if live:
            if own:
                types, pick = group.planet_types, self._pick_group_planet
                unset = own[0].source.planet_type is None
            else:
                types, pick = stage.planet_types, self._pick_planet
                unset = draft.planet_choices.get(stage.key) not in types
            planet = self._combo(table, any_type + list(types), 15 if any_type else 10,
                                 lambda value: pick(stage, value), key=f"{stage.key}/type")
            planet.set(_ANY_TYPE if any_type and unset else group.planet_type or "")
        else:
            planet = self._label(table, (group.planet_type if group is not None else None)
                                 or "Unknown planet", key=f"{stage.key}/own type")
        planet.grid(row=row, column=1, sticky="nw", padx=(0, _px(14)), pady=pady)

        ok = stage.problem is None
        cells = (f"{rate(stage.per_planet_per_hour)}/h"
                 if ok and stage.per_planet_per_hour > 0 else "—",
                 f"{rate(stage.demand_per_hour)}/h",
                 fixed2(stage.planets_exact) if ok else "—",
                 whole(stage.planets) if ok else "—")
        for column, text in enumerate(cells, start=2):
            self._number(table, f"{stage.key}/{column}", text, bold=column == 5).grid(
                row=row, column=column, sticky="ne", padx=(0, _px(14)), pady=pady)

        cell = self._frame(table, f"{stage.key}/template")
        cell.grid(row=row, column=6, sticky="nw", pady=pady)
        fits = [(name, template) for name, template in library
                if row_template_problem(template, stage, draft.yield_per_head) is None]
        own_source = own[0].source if own else None
        choices = [_AUTO_GENERATED]
        current = _AUTO_GENERATED
        if own_source is not None and own_source.kind == "template":
            in_library = (own_source.origin == "library"
                          and any(name == own_source.name for name, _t in fits))
            if in_library:
                current = f"{_LIBRARY_PREFIX}{own_source.name}"
            else:
                prefix = _PASTED_PREFIX if own_source.origin == "pasted" else _LIBRARY_PREFIX
                current = f"{prefix}{own_source.name}"
                choices.append(current)
        choices.extend(f"{_LIBRARY_PREFIX}{name}" for name, _t in fits)
        choices.append(_PASTE_CHOICE)
        menu = self._combo(cell, choices, 28,
                           lambda value: self._pick_template(stage, value, fits, current),
                           key="menu")
        menu.set(current)
        self._pack(menu, anchor=tk.W)
        if live and places is not None and places.planets:
            # Chaque planète a alors sa propre colonie, et ses propres boutons.
            return
        actions = self._pack(self._frame(cell, "actions"), anchor=tk.W, pady=(_px(3), 0))
        state = tk.NORMAL if group is not None and group.template is not None else tk.DISABLED
        self._pack(self._button(actions, "Copy JSON", lambda: self._copy(stage, group),
                                state=state, key="copy"), side=tk.LEFT, ipadx=_px(6))
        self._pack(self._button(actions, "Open in Build", lambda: self._open(stage, group),
                                state=state, key="open"),
                   side=tk.LEFT, padx=(_px(6), 0), ipadx=_px(6))

    def _paste_row(self, table, row, stage, draft):
        """Une boîte où coller le JSON d'une colonie, lue à mesure qu'on colle.

        Existe pour qu'un collage se fasse en un geste — la boîte prend le focus,
        Ctrl+V, un bouton — et qu'un JSON illisible ou une colonie qui ne convient
        pas soit refusé tout de suite, bouton grisé et raison sous la boîte, avec
        la même lecture que l'écran JSON. Miroir de `PasteBox`.
        """
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        # Neuve à chaque rendu : ce qu'elle lit dépend du plan du moment.
        self._renders += 1
        box = self._frame(table, f"paste{self._renders}")
        box.grid(row=row, column=0, columnspan=7, sticky="ew", pady=(0, _px(6)))
        self._label(box, f"Template JSON for {stage.product_name}", fg_key="fg_dim",
                    size=8).pack(anchor=tk.W)
        text = tk.Text(box, height=4, bg=EVE["bg_input"], fg=EVE["fg_bright"],
                       insertbackground=EVE["accent"], relief=tk.FLAT, wrap=tk.CHAR,
                       font=("Consolas", _fs(9)))
        text.pack(fill=tk.X, pady=(_px(2), _px(2)))
        note = self._label(box, "", fg_key="fg_dim", size=8, wrap=_px(1000))
        note.pack(anchor=tk.W)
        buttons = tk.Frame(box, bg=EVE["bg_card"])
        buttons.pack(anchor=tk.W, pady=(_px(3), 0))
        chosen = {"template": None}
        use = self._button(buttons, "Use for this row",
                           lambda: self._use_pasted(stage, chosen["template"]),
                           state=tk.DISABLED)
        use.pack(side=tk.LEFT, ipadx=_px(6))
        self._button(buttons, "Cancel", self._cancel_paste).pack(
            side=tk.LEFT, padx=(_px(6), 0), ipadx=_px(6))

        def read(_event=None):
            """Relit la boîte : l'aperçu de ce qu'une planète fera, ou le refus."""
            raw = text.get("1.0", tk.END)
            template, refusal = None, None
            if raw.strip():
                try:
                    parsed = json.loads(raw)
                    if not isinstance(parsed, dict) or "P" not in parsed:
                        raise ValueError("not a PI template (no structure list)")
                    refusal = row_template_problem(parsed, stage, draft.yield_per_head)
                    template = parsed if refusal is None else None
                except (ValueError, TypeError, KeyError) as exc:
                    refusal = f"That is not template JSON: {exc}"
            chosen["template"] = template
            if template is not None:
                planet = _PLANET_NAMES.get(template.get("Pln")) or "an unknown planet type"
                made = makes_per_hour(template, stage.product_name, draft.yield_per_head)
                note.config(text=f"{pasted_name(template)}: {rate(made)} "
                                 f"{stage.product_name}/h per planet, on {planet}.",
                            fg=EVE["fg"])
            else:
                note.config(text=refusal or "", fg=EVE["red_text"])
            use.config(state=tk.NORMAL if template is not None else tk.DISABLED)

        def modified(_event=None):
            """Relit la boîte à chaque changement, frappe, Ctrl+V ou menu.

            `<<Modified>>` ne part que quand le drapeau passe à vrai : on le
            remet à faux pour entendre le changement suivant, et ce second
            événement, drapeau déjà faux, ne relit rien.
            """
            if text.edit_modified():
                text.edit_modified(False)
                read()

        text.bind("<<Modified>>", modified)
        text.after_idle(text.focus_set)

    def _set_row(self, stage, groups):
        """Remplace les groupes d'une ligne ; aucun la ramène à l'auto-générée."""
        self._set_draft(with_groups(self.draft, stage.product_name, groups), delay=False)

    def _pick_template(self, stage, value, fits, current):
        """Le choix du menu Template d'une ligne.

        « Paste JSON… » ouvre la boîte sous la ligne sans rien changer au plan ;
        le choix déjà affiché ne fait rien.
        """
        if value == _PASTE_CHOICE:
            self._pasting = stage.key
            self.refresh_now()
            return
        self._pasting = None
        if value == current:
            self.refresh_now()
            return
        if value == _AUTO_GENERATED:
            self._set_row(stage, ())
            return
        if value.startswith(_LIBRARY_PREFIX):
            name = value[len(_LIBRARY_PREFIX):]
            for entry_name, template in fits:
                if entry_name == name:
                    self._set_row(stage, (PlanGroupDraft(
                        id="g1", source=GroupSource("template", origin="library",
                                                    name=entry_name, template=template),
                        planets=None),))
                    return

    def _pick_group_planet(self, stage, planet_type):
        """Le type de planète du groupe auto-généré que la ligne porte déjà."""
        own = (self.draft.groups or {}).get(stage.product_name) or ()
        if not own:
            return
        first = own[0]
        planet_type = None if planet_type == _ANY_TYPE else planet_type
        self._set_row(stage, (PlanGroupDraft(id=first.id,
                                             source=GroupSource("live", planet_type=planet_type),
                                             planets=first.planets),) + tuple(own[1:]))

    def _use_pasted(self, stage, template):
        """La colonie collée devient le gabarit de la ligne."""
        if template is None:
            return
        self._pasting = None
        self._set_row(stage, (PlanGroupDraft(
            id="g1", source=GroupSource("template", origin="pasted",
                                        name=pasted_name(template), template=template),
            planets=None),))

    def _cancel_paste(self):
        """Ferme la boîte de collage sans rien changer."""
        self._pasting = None
        self.refresh_now()

    def _pick_planet(self, stage, planet_type):
        """Le type de planète choisi pour une étape, retenu par sa clé, ou oublié."""
        if planet_type == _ANY_TYPE:
            planet_type = None
        elif planet_type not in stage.planet_types:
            return
        self._set_draft(with_planet(self.draft, stage, planet_type), delay=False)

    def _copy(self, stage, group, planet=None):
        """Copie le gabarit d'un groupe tel qu'EVE l'attend, en JSON compact.

        Existe pour donner la colonie en un clic, sans passer par Build. Même
        texte que le bouton Copy de l'écran JSON : les séparateurs par défaut de
        `json.dumps`, ceux qu'EVE relit. Un gabarit collé ou pris dans la
        bibliothèque ressort tel qu'il a été compté. Pour une planète nommée,
        c'est la colonie de cette planète, à son type et à sa taille.

        Rend la raison d'un échec, « » une fois le gabarit copié.
        """
        template = (group.template if planet is None
                    else colony_for_planet(stage, group, self.draft, planet))
        problem = ""
        if template is None:
            problem = (f"Nothing to copy: this {stage.product_name} colony does not fit on "
                       f"{'this planet' if planet is None else planet.name}.")
            self._status = problem
        else:
            root = self.app.root
            root.clipboard_clear()
            root.clipboard_append(json.dumps(template, default=str))
            chain = group.chain_name or stage.chain_name
            if planet is not None:
                what = f"({chain}, {planet.name}, {planet.planet_type})"
            elif group.source == "live":
                what = f"({chain}, {group.planet_type or 'no planet'})"
            else:
                what = f"({group.name}, {group.planet_type or 'unknown planet'})"
            self._status = f"Copied the {stage.product_name} planet {what} as compact JSON."
        try:
            self.status_label.config(text=self._status)
        except (AttributeError, tk.TclError):
            pass
        return problem

    def _open(self, stage, group, planet=None):
        """La colonie de cette ligne, sur Build : celle que le plan a comptée, ou
        celle de cette planète nommée.
        """
        self.app._open_plan_group(stage, group, self.draft, planet)

    # ── La molette ──────────────────────────────────────────────────────

    def _over_page(self, widget):
        """Le pointeur est-il au-dessus de cette page."""
        node = widget
        while node is not None:
            if node is self.viewport:
                return True
            node = getattr(node, "master", None)
        return False

    def _scroll(self, event):
        """Fait défiler la page d'un cran de molette, si elle dépasse la vue."""
        if self.body.winfo_reqheight() <= self.viewport.winfo_height():
            return
        self.viewport.yview_scroll(int(-event.delta / 120), "units")

    def _wheel(self, event):
        """Le gestionnaire posé sur « all » : ne fait rien hors de la page."""
        try:
            if not self.viewport.winfo_exists() or not self._over_page(event.widget):
                return
        except (AttributeError, tk.TclError):
            # event.widget est parfois un nom plutôt qu'un widget.
            return
        self._scroll(event)

    def _wheel_break(self, event):
        """La molette au-dessus d'une liste : la page défile, la valeur reste."""
        try:
            self._scroll(event)
        except tk.TclError:
            pass
        return "break"
