"""Univers Scout hors-ligne : résolution, sauts et planètes, sans réseau.

Le scanner interrogeait l'ESI pour tout : une requête par système pour ses
stargates, une par stargate pour sa destination, une par planète pour son type.
Un scan à 5 sauts, c'était des centaines d'allers-retours, et rien du tout quand
l'ESI était en panne. Ces réponses ne changent qu'à une mise à jour du SDE, donc
elles sont livrées avec l'outil et lues en mémoire.

Format du fichier (compact volontairement — 8 490 systèmes tiennent en 2,6 Mo) :

    systems: [ [id, nom, sécurité, [ids voisins], [[id, nom, typeId, rayon], …]], … ]
"""
import json
import math
import os
import sys
from collections import deque
from dataclasses import dataclass

# Le fichier ne porte que des type ids ; le reste de l'outil parle en noms.
PLANET_TYPE_NAMES = {
    11: "Temperate", 12: "Ice", 13: "Gas",
    2014: "Oceanic", 2015: "Lava", 2016: "Barren",
    2017: "Storm", 2063: "Plasma",
}

UNIVERSE_FILENAME = "scout-universe.json"

# Au-delà, le parcours couvrirait une bonne partie de la carte et la liste ne
# servirait plus à rien.
MIN_JUMPS = 0
MAX_JUMPS = 10

# Index dans un enregistrement système du fichier compact.
_ID, _NAME, _SECURITY, _GATES, _PLANETS = range(5)


def _base_path():
    """Racine de l'application : le dossier de l'exe gelé, sinon celui du projet."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def default_universe_path():
    """L'instantané SDE livré, dans le paquet PyInstaller ou à côté de l'exe.

    Même raison que `bundled_path` dans PI : gelée en un fichier, l'archive
    est déballée dans `sys._MEIPASS`, pas à côté de l'exe. Sans ce premier
    regard, le scanner retombait sur les téléchargements ESI alors que ses
    2,6 Mo de données voyageaient dans l'exe.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidate = os.path.join(bundle, "data", UNIVERSE_FILENAME)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(_base_path(), "data", UNIVERSE_FILENAME)


class ScoutError(Exception):
    """Une erreur dont le message est écrit pour le joueur : l'écran l'affiche
    telle quelle.
    """


@dataclass(frozen=True)
class ScoutScan:
    """Un parcours terminé : d'où il part, et chaque système atteint.

    `systems` : {id système → sa fiche}, dans la forme de `system_entry`.
    """
    origin_id: int
    origin_name: str
    systems: dict


def is_high_sec(security):
    """Vrai pour un système high-sec, comme le jeu le décide.

    Existe parce qu'EVE arrondit la sécurité à une décimale : 0.45 s'affiche
    0.5 et CONCORD y répond. Lire la valeur brute du SDE, jamais celle à deux
    décimales : quinze systèmes à 0.448 y passeraient à tort. L'arrondi est
    écrit à la main, car `round` de Python enverrait 4,5 vers 4.
    """
    return security is not None and math.floor(security * 10 + 0.5) >= 5


def jump_count(jumps):
    """Un nombre de sauts, avec son pluriel."""
    return f"{jumps} jump{'' if jumps == 1 else 's'}"


class ScoutUniverse:
    """Un instantané du SDE, indexé pour être interrogé sans réseau."""

    def __init__(self, payload):
        """Indexe l'instantané une fois, pour que chaque recherche du scout
        soit locale et immédiate.
        """
        self.sde_build = payload.get("sde", {}).get("buildNumber")
        self.sde_released = payload.get("sde", {}).get("releaseDate")
        systems = payload.get("systems", [])
        self._by_id = {record[_ID]: record for record in systems}
        # Un seul index minuscule sert la résolution exacte et les suggestions ;
        # 8 490 noms, donc le balayage linéaire des suggestions est gratuit.
        self._by_lower_name = {record[_NAME].lower(): record[_ID]
                               for record in systems}
        # En ordre alphabétique, comme l'outil web : l'ordre du fichier est
        # celui des identifiants, et la liste proposée semblait mélangée.
        self._names = sorted((record[_NAME] for record in systems), key=str.casefold)

    @classmethod
    def from_file(cls, path):
        """Charge un instantané. Lève FileNotFoundError plutôt que de scanner à vide."""
        with open(path, "r", encoding="utf-8") as handle:
            return cls(json.load(handle))

    @property
    def system_count(self):
        """Le nombre de systèmes ; les tests s'en servent pour reconnaître un instantané tronqué."""
        return len(self._by_id)

    @property
    def planet_count(self):
        """Le nombre de planètes de l'instantané, tous systèmes confondus."""
        return sum(len(record[_PLANETS]) for record in self._by_id.values())

    def resolve(self, system_name):
        """Nom de système → id, insensible à la casse et aux espaces. None si inconnu."""
        if not system_name:
            return None
        return self._by_lower_name.get(system_name.strip().lower())

    def suggest(self, query, limit=10):
        """Complétion pour le champ de saisie : les préfixes d'abord, puis le reste."""
        needle = (query or "").strip().lower()
        if not needle:
            return []
        starts, contains = [], []
        for name in self._names:
            lower = name.lower()
            if lower.startswith(needle):
                starts.append(name)
            elif needle in lower:
                contains.append(name)
            if len(starts) >= limit:
                break
        return (starts + contains)[:limit]

    def has_gates(self, system_id):
        """Vrai si des portes partent de ce système. Un trou de ver n'en a pas :
        chercher plus loin n'y donnerait rien.
        """
        return bool(self._by_id[system_id][_GATES])

    def reachable(self, start_id, jumps, high_sec_only=False):
        """Parcours en largeur du réseau de portes : {id système → nombre de sauts}.

        En largeur, donc le premier passage sur un système est bien la route la
        plus courte — et chaque système n'est visité qu'une fois. Avec
        `high_sec_only`, le parcours ne traverse que des systèmes high-sec : une
        poche high-sec derrière du low-sec n'est pas « proche » pour qui ne veut
        pas y passer.
        """
        if start_id not in self._by_id:
            return {}
        distances = {start_id: 0}
        queue = deque([start_id])
        while queue:
            current = queue.popleft()
            depth = distances[current]
            if depth >= jumps:
                continue
            for neighbour in self._by_id[current][_GATES]:
                if neighbour in distances or neighbour not in self._by_id:
                    continue
                if high_sec_only and not is_high_sec(self._by_id[neighbour][_SECURITY]):
                    continue
                distances[neighbour] = depth + 1
                queue.append(neighbour)
        return distances

    def system_entry(self, system_id, jump_dist=0):
        """Un système dans la forme que le rendu des résultats attend déjà."""
        record = self._by_id.get(system_id)
        if record is None:
            return None
        return {
            "name": record[_NAME],
            # « + 0.0 » : arrondi, -0.004 donne -0.0, qui s'affichait « -0.00 ».
            "security": round(record[_SECURITY], 2) + 0.0,
            "jump_dist": jump_dist,
            "planets": [
                {
                    "planet_id": planet[0],
                    "name": planet[1],
                    "type": PLANET_TYPE_NAMES.get(planet[2], "Unknown"),
                    "radius": planet[3],
                }
                for planet in record[_PLANETS]
            ],
        }

    def scan(self, start_id, jumps):
        """Tout ce qu'un scan de proximité renvoyait, sans une seule requête."""
        return {system_id: self.system_entry(system_id, hops)
                for system_id, hops in self.reachable(start_id, jumps).items()}

    def walk(self, system_name, jumps, high_sec_only=False):
        """Le parcours que le Planner refait à chaque changement du plan.

        Existe à part de `scan` parce que le Planner part d'un nom tapé, peut
        rester en high-sec, et doit pouvoir dire pourquoi il ne cherche rien :
        lève `ScoutError`, au message prêt à afficher. Miroir de `walkUniverse`.
        """
        name = (system_name or "").strip()
        if not name:
            raise ScoutError("Enter a system name first.")
        start_id = self.resolve(name)
        if start_id is None:
            raise ScoutError(f'"{name}" was not found.')
        origin = self._by_id[start_id]
        if high_sec_only and not is_high_sec(origin[_SECURITY]):
            raise ScoutError(f"{origin[_NAME]} is not a high-sec system. "
                             "Untick High-sec only, or start somewhere else.")
        reached = self.reachable(start_id, jumps, high_sec_only)
        return ScoutScan(start_id, origin[_NAME],
                         {system_id: self.system_entry(system_id, hops)
                          for system_id, hops in reached.items()})


_CACHED = None


def load_universe(path=None):
    """Charge l'instantané une fois pour toutes.

    Une session qui n'ouvre jamais le Scout ne doit rien payer, donc rien n'est
    lu à l'import.
    """
    global _CACHED
    if _CACHED is None:
        _CACHED = ScoutUniverse.from_file(path or default_universe_path())
    return _CACHED
