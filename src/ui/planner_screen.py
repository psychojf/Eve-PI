"""L'écran Planner : ce qu'il faut de planètes pour des produits à un débit, et
le gabarit de chacune.

Portage de `WEBTOOL/src/features/planner/PlannerScreen.tsx` (2026-11-06), pour
remplacer un tableur tenu à la main par un contact de JF : on entre ce qu'on
veut produire et comment, et on voit aussitôt combien de planètes de chaque
sorte, sur quel type de planète, et la colonie de chacune — à copier pour EVE
ou à ouvrir dans Build. Aucun prix et aucun appel réseau : la taxe de douane se
calcule sur les valeurs fixes du jeu.

Le brouillon vit sur l'application (`app._planner_draft`) et non ici, pour
qu'un plan survive à l'aller-retour vers Build et à la reconstruction de
l'interface quand la taille du texte change.
"""
import json
import math
import tkinter as tk
from decimal import ROUND_HALF_UP, Decimal
from tkinter import ttk

from src.services.customs_tax import customs_tax_per_hour
from src.pi_data import PLANET_TYPES
from src.services.planner_model import (PLANNER_RADIUS_KM, GroupSource, PlanGroupDraft,
                                        PlanTarget, build_plan, makes_per_hour,
                                        plannable_products, route_choices,
                                        row_template_problem, target_problem,
                                        tax_rate_problem, with_groups, with_planet,
                                        with_target, yield_problem)

# Le mois du tableur : 365 jours × 24 h ÷ 12.
HOURS_PER_MONTH = 730
_COMMAND_CENTRE_LEVELS = (0, 1, 2, 3, 4, 5)
_PLANETS_PER_CHARACTER = (1, 2, 3, 4, 5, 6)
_CHOOSE_PRODUCT = "Choose a product"
_CHOOSE_ROUTE = "Choose a product first"
# Le délai avant de refaire le plan après une frappe : chaque chiffre tapé ne
# doit pas rebâtir trente colonies.
_REFRESH_DELAY_MS = 250
# Le menu Template d'une ligne. Une liste Tk ne sait pas grouper ses lignes :
# l'origine passe dans le libellé, comme le niveau dans la liste des produits.
_AUTO_GENERATED = "Auto-generated"
_LIBRARY_PREFIX = "Library: "
_PASTED_PREFIX = "Pasted: "
_PASTE_CHOICE = "Paste JSON…"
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
    curseur. Le plan, lui, se redessine en entier à chaque changement, après
    un court délai.
    """

    def __init__(self, app, parent):
        """Monte l'écran dans `parent` et dessine le plan du brouillon courant."""
        self.app = app
        self.parent = parent
        self._job = None
        self._status = ""
        # La ligne dont la boîte de collage est ouverte, par `stage.key`.
        self._pasting = None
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
        self.viewport, self.body, self._bar = viewport, body, bar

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

        self.results = tk.Frame(body, bg=EVE["bg_deep"])
        self.results.pack(fill=tk.BOTH, expand=True, pady=(_px(10), 0))
        self._render_targets()

    def _card(self, parent, title):
        """Une carte titrée, aux couleurs des cartes de l'écran JSON ; renvoie son intérieur."""
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        outer = tk.Frame(parent, bg=EVE["bg_card"], highlightthickness=1,
                         highlightbackground=EVE["border"])
        outer.pack(fill=tk.X, pady=(0, _px(10)))
        inner = tk.Frame(outer, bg=EVE["bg_card"])
        inner.pack(fill=tk.BOTH, expand=True, padx=_px(14), pady=_px(10))
        tk.Label(inner, text=title, bg=EVE["bg_card"], fg=EVE["accent_text"],
                 font=("Segoe UI", _fs(8), "bold"), anchor=tk.W).pack(
                     fill=tk.X, pady=(0, _px(8)))
        return inner

    def _button(self, parent, text, command, state=tk.NORMAL):
        """Un bouton plat aux couleurs du thème, celui des cartes de l'écran JSON."""
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs
        return tk.Button(parent, text=text, font=("Segoe UI", _fs(9)),
                         bg=EVE["bg_input"], fg=EVE["fg_bright"],
                         activebackground=EVE["border_hi"],
                         activeforeground=EVE["fg_bright"],
                         disabledforeground=EVE["fg_dim"], relief=tk.FLAT,
                         cursor="hand2", command=command, state=state)

    def _label(self, parent, text, fg_key="fg", size=9, bold=False, wrap=None, bg_key="bg_card"):
        """Un libellé aux couleurs du thème ; `wrap` en pixels déjà mis à l'échelle."""
        PI = _pi()
        EVE, _fs = PI.EVE, PI._fs
        font = ("Segoe UI", _fs(size), "bold") if bold else ("Segoe UI", _fs(size))
        options = dict(text=text, bg=EVE[bg_key], fg=EVE[fg_key], font=font,
                       anchor=tk.W, justify=tk.LEFT)
        if wrap:
            options["wraplength"] = wrap
        return tk.Label(parent, **options)

    def _combo(self, parent, values, width, command):
        """Une liste déroulante en lecture seule dont la molette fait défiler la page.

        Une `ttk.Combobox` change de valeur sous la molette : dans une page qui
        défile, la survoler en descendant changerait le type de planète d'une
        étape. La molette est donc détournée vers la page, avant la classe.
        """
        PI = _pi()
        combo = ttk.Combobox(parent, values=values, state="readonly", width=width,
                             font=("Segoe UI", PI._fs(9)))
        combo.bind("<<ComboboxSelected>>", lambda _e: command(combo.get()))
        combo.bind("<MouseWheel>", self._wheel_break)
        return combo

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
        """La route, le command center, le rendement, la taxe et les planètes
        par personnage, sur une rangée.
        """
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

        how = field(0, "How")
        self.how_combo = self._combo(how, [], 34, self._pick_route)
        self.how_combo.pack(anchor=tk.W, pady=(_px(2), 0))

        cc = field(1, "Command centre")
        self.cc_combo = self._combo(cc, [f"Level {level}" for level in _COMMAND_CENTRE_LEVELS],
                                    9, self._pick_level)
        self.cc_combo.set(f"Level {draft.command_center_level}")
        self.cc_combo.pack(anchor=tk.W, pady=(_px(2), 0))

        yield_cell = field(2, "Yield per head per hour")
        self.yield_entry = self._entry(yield_cell, shown(draft.yield_per_head), 9,
                                       self._type_yield)
        self.yield_entry.pack(anchor=tk.W, pady=(_px(2), 0))
        self.yield_note = self._label(yield_cell, "", fg_key="fg_dim", size=8, wrap=_px(260))
        self.yield_note.pack(anchor=tk.W, pady=(_px(2), 0))

        tax_cell = field(3, "Customs tax (%)")
        self.tax_entry = self._entry(tax_cell, shown(draft.tax_rate_percent), 7,
                                     self._type_tax)
        self.tax_entry.pack(anchor=tk.W, pady=(_px(2), 0))
        self.tax_note = self._label(tax_cell, "", fg_key="orange", size=8, wrap=_px(220))

        per = field(4, "Planets per character")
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
        from dataclasses import replace
        draft = self.draft
        self._set_draft(replace(draft, targets=draft.targets + (PlanTarget(None, 1),)),
                        rebuild_targets=True, delay=False)

    def _remove_target(self, index):
        """Retire une ligne ; la dernière reste, faute de quoi rien ne se planifie."""
        from dataclasses import replace
        draft = self.draft
        if len(draft.targets) <= 1:
            return
        targets = tuple(t for position, t in enumerate(draft.targets) if position != index)
        self._set_draft(replace(draft, targets=targets), rebuild_targets=True, delay=False)

    def _pick_route(self, label):
        """La route choisie dans « How », retenue par ses niveaux."""
        from dataclasses import replace
        for route in route_choices(self.draft):
            if route.label == label:
                self._set_draft(replace(self.draft, via=route.via), delay=False)
                return

    def _pick_level(self, label):
        """Le niveau du command center de chaque colonie du plan."""
        from dataclasses import replace
        try:
            level = int(label.split()[-1])
        except (ValueError, IndexError):
            return
        self._set_draft(replace(self.draft, command_center_level=level), delay=False)

    def _type_yield(self, text):
        """Le rendement par tête, lu à chaque frappe."""
        from dataclasses import replace
        self.app._planner_draft = replace(self.draft, yield_per_head=number_from(text))
        self._sync_setting_notes()
        self._schedule_refresh()

    def _type_tax(self, text):
        """Le taux de douane, lu à chaque frappe."""
        from dataclasses import replace
        self.app._planner_draft = replace(self.draft, tax_rate_percent=number_from(text))
        self._sync_setting_notes()
        self._schedule_refresh()

    def _pick_per_character(self, label):
        """Combien de planètes un personnage tient."""
        from dataclasses import replace
        try:
            count = int(label)
        except ValueError:
            return
        self._set_draft(replace(self.draft, planets_per_character=count), delay=False)

    def _sync_setting_notes(self):
        """L'aide ou l'alerte sous le rendement, l'alerte sous la taxe."""
        PI = _pi()
        EVE, _px = PI.EVE, PI._px
        problem = yield_problem(self.draft.yield_per_head)
        if problem is None:
            self.yield_note.config(text="An assumption, not a measurement — check it "
                                        "against your own planets.", fg=EVE["fg_dim"])
        else:
            self.yield_note.config(text=problem, fg=EVE["orange"])
        tax = tax_rate_problem(self.draft.tax_rate_percent)
        if tax is None:
            self.tax_note.pack_forget()
        else:
            self.tax_note.config(text=tax)
            self.tax_note.pack(anchor=tk.W, pady=(_px(2), 0))

    # ── Le plan ─────────────────────────────────────────────────────────

    def refresh_now(self):
        """Refait le plan du brouillon et redessine tout ce qui en dépend."""
        self._job = None
        try:
            if not self.results.winfo_exists():
                return
        except tk.TclError:
            return
        draft = self.draft
        plan = build_plan(draft)
        self._plan = plan
        self._sync_routes(draft, plan)
        for child in self.results.winfo_children():
            child.destroy()
        self._render_plan(draft, plan)

    def _sync_routes(self, draft, plan):
        """La liste « How » : les routes du sommet du moment, celle du plan affichée."""
        routes = route_choices(draft)
        if not routes:
            self.how_combo.configure(values=[_CHOOSE_ROUTE])
            self.how_combo.set(_CHOOSE_ROUTE)
            self.how_combo.state(["disabled"])
            return
        self.how_combo.state(["!disabled"])
        self.how_combo.configure(values=[route.label for route in routes])
        self.how_combo.set(plan.route.label if plan.route is not None else routes[0].label)

    def _render_plan(self, draft, plan):
        """Les problèmes, le résumé, les notes, puis une table par sorte de planète."""
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        out = self.results
        wrap = _px(1100)

        if plan.problems:
            box = tk.Frame(out, bg=EVE["bg_card"], highlightthickness=1,
                           highlightbackground=EVE["orange"])
            box.pack(fill=tk.X, pady=(0, _px(10)))
            head = ("Nothing can be planned yet:" if not plan.stages
                    else "This plan is incomplete — these planets cannot be built:")
            self._label(box, head, fg_key="orange", bold=True, wrap=wrap).pack(
                fill=tk.X, padx=_px(12), pady=(_px(8), _px(2)))
            for problem in plan.problems:
                self._label(box, f"•  {problem}", fg_key="fg", wrap=wrap).pack(
                    fill=tk.X, padx=_px(12))
            tk.Frame(box, bg=EVE["bg_card"], height=_px(6)).pack()

        if not plan.stages:
            if not plan.problems:
                self._label(out, "Choose a product to see the planets it takes.",
                            fg_key="fg_dim", bg_key="bg_deep").pack(fill=tk.X)
            return

        tax_issue = tax_rate_problem(draft.tax_rate_percent)
        tax = (None if tax_issue is not None
               else customs_tax_per_hour(plan.exports, plan.imports, draft.tax_rate_percent))
        stats = tk.Frame(out, bg=EVE["bg_deep"])
        stats.pack(fill=tk.X, pady=(0, _px(8)))
        for value, label in (
                (whole(plan.total_planets), "planets"),
                (whole(plan.factory_planets), "factory planets"),
                (whole(plan.extraction_planets), "extraction planets"),
                (whole(plan.characters),
                 f"characters at {draft.planets_per_character} planets each"),
                ("—" if tax is None else f"{whole(tax.total_per_hour)} ISK",
                 "customs tax per hour"),
                ("—" if tax is None else f"{whole(tax.total_per_hour * HOURS_PER_MONTH)} ISK",
                 "customs tax per month")):
            cell = tk.Frame(stats, bg=EVE["bg_card"], highlightthickness=1,
                            highlightbackground=EVE["border"])
            cell.pack(side=tk.LEFT, padx=(0, _px(8)), ipadx=_px(12), ipady=_px(4))
            tk.Label(cell, text=value, bg=EVE["bg_card"], fg=EVE["fg_bright"],
                     font=("Segoe UI", _fs(14), "bold")).pack(anchor=tk.W, padx=_px(10))
            tk.Label(cell, text=label, bg=EVE["bg_card"], fg=EVE["fg_dim"],
                     font=("Segoe UI", _fs(8))).pack(anchor=tk.W, padx=_px(10))

        if tax is not None:
            self._label(out, f"Customs tax at {rate(draft.tax_rate_percent)}%: "
                             f"{whole(tax.export_per_hour)} ISK/h on exports, "
                             f"{whole(tax.import_per_hour)} ISK/h on imports, charged on "
                             f"the game's fixed value per tier. A month is "
                             f"{HOURS_PER_MONTH} hours.",
                        fg_key="fg_dim", size=8, wrap=wrap, bg_key="bg_deep").pack(fill=tk.X)
        self._label(out, f"Each planet is the colony Build generates at command centre "
                         f"level {draft.command_center_level} on a "
                         f"{PLANNER_RADIUS_KM:,} km planet. Planets needed are exact; the "
                         f"count to build rounds each kind up.",
                    fg_key="fg_dim", size=8, wrap=wrap, bg_key="bg_deep").pack(fill=tk.X)
        self.status_label = self._label(out, self._status, fg_key="accent_text", size=8,
                                        wrap=wrap, bg_key="bg_deep")
        self.status_label.pack(fill=tk.X, pady=(_px(2), _px(8)))

        # Une section par chaîne, dans l'ordre du plan (le niveau le plus haut
        # d'abord) : c'est la chaîne qui dit quels gabarits une ligne accepte.
        sections = {}
        for stage in plan.stages:
            sections.setdefault(stage.chain_name, []).append(stage)
        library = self._library_entries()
        for chain_name, stages in sections.items():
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
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        card = self._card(parent, chain_name.upper())
        table = tk.Frame(card, bg=EVE["bg_card"])
        table.pack(fill=tk.X)
        table.columnconfigure(0, weight=1)
        heads = ("Makes", "Planet", "Each planet", "Needed", "Planets needed", "Build",
                 "Template")
        for column, text in enumerate(heads):
            tk.Label(table, text=text, bg=EVE["bg_card"], fg=EVE["fg_dim"],
                     font=("Segoe UI", _fs(8), "bold"),
                     anchor=tk.W if column < 2 or column == 6 else tk.E).grid(
                         row=0, column=column, sticky="ew", padx=(0, _px(14)),
                         pady=(0, _px(4)))

        row = 1
        for stage in stages:
            self._stage_row(table, row, stage, draft, library)
            row += 1
            if self._pasting == stage.key:
                self._paste_row(table, row, stage, draft)
                row += 1

        built = [stage for stage in stages if stage.problem is None]
        exact = sum(stage.planets_exact for stage in built)
        build = sum(stage.planets for stage in built)
        tk.Frame(table, bg=EVE["border"], height=1).grid(
            row=row, column=0, columnspan=len(heads), sticky="ew", pady=(_px(4), _px(4)))
        row += 1
        self._label(table, "Total", fg_key="fg_bright", bold=True).grid(
            row=row, column=0, sticky="w", padx=(0, _px(14)))
        for column, text, bold in ((4, fixed2(exact), False), (5, whole(build), True)):
            tk.Label(table, text=text, bg=EVE["bg_card"],
                     fg=EVE["fg_bright"] if bold else EVE["fg"],
                     font=("Consolas", _fs(10), "bold") if bold else ("Consolas", _fs(10)),
                     anchor=tk.E).grid(row=row, column=column, sticky="e",
                                       padx=(0, _px(14)))

    def _stage_row(self, table, row, stage, draft, library):
        """Une ligne du plan : ce qu'elle fait, où, combien, et son gabarit.

        Le menu Template n'offre que les colonies de la bibliothèque qui tournent
        la chaîne de la ligne (`row_template_problem`) ; une colonie choisie puis
        supprimée de la bibliothèque reste nommée telle qu'elle est comptée.
        """
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        pady = (_px(3), _px(3))
        own = (draft.groups or {}).get(stage.product_name) or ()
        group = stage.groups[0] if stage.groups else None
        live = group is not None and group.source == "live"

        makes = tk.Frame(table, bg=EVE["bg_card"])
        makes.grid(row=row, column=0, sticky="nw", padx=(0, _px(14)), pady=pady)
        self._label(makes, stage.product_name, fg_key="fg_bright", bold=True).pack(anchor=tk.W)
        if stage.note:
            self._label(makes, stage.note, fg_key="fg_dim", size=8, wrap=_px(360)).pack(
                anchor=tk.W)
        if stage.surplus_per_hour:
            also = ", ".join(f"{rate(per_hour)} {name}/h"
                             for name, per_hour in stage.surplus_per_hour.items())
            self._label(makes, f"Also makes {also} that nothing in this plan uses.",
                        fg_key="fg_dim", size=8, wrap=_px(360)).pack(anchor=tk.W)
        if stage.problem:
            self._label(makes, stage.problem, fg_key="red_text", size=8, wrap=_px(360)).pack(
                anchor=tk.W)
        elif group is not None and group.problem:
            self._label(makes, group.problem, fg_key="red_text", size=8, wrap=_px(360)).pack(
                anchor=tk.W)

        if live and not own:
            planet = self._combo(table, list(stage.planet_types), 10,
                                 lambda value, s=stage: self._pick_planet(s, value))
            planet.set(stage.planet_type or "")
        elif live:
            planet = self._combo(table, list(group.planet_types), 10,
                                 lambda value, s=stage: self._pick_group_planet(s, value))
            planet.set(group.planet_type or "")
        else:
            planet = self._label(table, (group.planet_type if group is not None else None)
                                 or "Unknown planet", fg_key="fg")
        planet.grid(row=row, column=1, sticky="nw", padx=(0, _px(14)), pady=pady)

        ok = stage.problem is None
        cells = (f"{rate(stage.per_planet_per_hour)}/h"
                 if ok and stage.per_planet_per_hour > 0 else "—",
                 f"{rate(stage.demand_per_hour)}/h",
                 fixed2(stage.planets_exact) if ok else "—",
                 whole(stage.planets) if ok else "—")
        for offset, text in enumerate(cells):
            bold = offset == 3
            tk.Label(table, text=text, bg=EVE["bg_card"],
                     fg=EVE["fg_bright"] if bold else EVE["fg"],
                     font=("Consolas", _fs(10), "bold") if bold else ("Consolas", _fs(10)),
                     anchor=tk.E).grid(row=row, column=2 + offset, sticky="ne",
                                       padx=(0, _px(14)), pady=pady)

        cell = tk.Frame(table, bg=EVE["bg_card"])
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
                           lambda value, s=stage, f=fits, c=current:
                           self._pick_template(s, value, f, c))
        menu.set(current)
        menu.pack(anchor=tk.W)
        actions = tk.Frame(cell, bg=EVE["bg_card"])
        actions.pack(anchor=tk.W, pady=(_px(3), 0))
        state = tk.NORMAL if group is not None and group.template is not None else tk.DISABLED
        self._button(actions, "Copy JSON", lambda s=stage, g=group: self._copy(s, g),
                     state=state).pack(side=tk.LEFT, ipadx=_px(6))
        self._button(actions, "Open in Build", lambda s=stage, g=group: self._open(s, g),
                     state=state).pack(side=tk.LEFT, padx=(_px(6), 0), ipadx=_px(6))

    def _paste_row(self, table, row, stage, draft):
        """Une boîte où coller le JSON d'une colonie, lue à mesure qu'on colle.

        Existe pour qu'un collage se fasse en un geste — la boîte prend le focus,
        Ctrl+V, un bouton — et qu'un JSON illisible ou une colonie qui ne convient
        pas soit refusé tout de suite, bouton grisé et raison sous la boîte, avec
        la même lecture que l'écran JSON. Miroir de `PasteBox`.
        """
        PI = _pi()
        EVE, _fs, _px = PI.EVE, PI._fs, PI._px
        box = tk.Frame(table, bg=EVE["bg_card"])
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
        """Le type de planète choisi pour une étape, retenu par sa clé."""
        if planet_type not in stage.planet_types:
            return
        self._set_draft(with_planet(self.draft, stage, planet_type), delay=False)

    def _copy(self, stage, group):
        """Copie le gabarit d'un groupe tel qu'EVE l'attend, en JSON compact.

        Existe pour donner la colonie en un clic, sans passer par Build. Même
        texte que le bouton Copy de l'écran JSON : les séparateurs par défaut de
        `json.dumps`, ceux qu'EVE relit. Un gabarit collé ou pris dans la
        bibliothèque ressort tel qu'il a été compté.
        """
        if group is None or group.template is None:
            return
        root = self.app.root
        root.clipboard_clear()
        root.clipboard_append(json.dumps(group.template, default=str))
        what = (f"({group.chain_name or stage.chain_name}, {group.planet_type or 'no planet'})"
                if group.source == "live"
                else f"({group.name}, {group.planet_type or 'unknown planet'})")
        self._status = f"Copied the {stage.product_name} planet {what} as compact JSON."
        try:
            self.status_label.config(text=self._status)
        except (AttributeError, tk.TclError):
            pass

    def _open(self, stage, group):
        """La colonie de cette ligne, sur Build : celle que le plan a comptée."""
        if group is None or group.template is None:
            return
        self.app._open_plan_group(stage, group, self.draft)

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
