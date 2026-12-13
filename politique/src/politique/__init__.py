"""Pure-Améthyste — moteur de politique et confirmations (chantier C2).

Le gardien du système : compile les règles YAML de sensibilité en
gardes mécaniques (strict -> code Python) et en extraits de prompt
système (jugement -> texte pour les acteurs), classe chaque requête sur
les axes Donnée/Action/Destination, décide du niveau de confirmation
et gère les actions en attente (TTL, confirmation multi-surfaces).

Format YAML documenté dans docs/politique.md. Au doute de
classification : routage privé — jamais de refus, jamais d'avertissement.
"""

from .actions import ActionEnAttente, MagasinActions, ResultatTranchage, StatutAction
from .api import creer_router
from .compilateur import PolitiqueCompilee, compiler
from .decision import Decision, GardeInfo, PromptExtrait, RouteAutorisee
from .erreurs import ErreurPolitique
from .moteur import Contexte, MoteurPolitique, Requete
from .schema import VERSION_POLITIQUE
from .validateur import Politique, charger_politique, chemin_regles_defaut

__version__ = "0.1.0"

__all__ = [
    "VERSION_POLITIQUE",
    "ActionEnAttente",
    "Contexte",
    "Decision",
    "ErreurPolitique",
    "GardeInfo",
    "MagasinActions",
    "MoteurPolitique",
    "Politique",
    "PolitiqueCompilee",
    "PromptExtrait",
    "Requete",
    "ResultatTranchage",
    "RouteAutorisee",
    "StatutAction",
    "charger_politique",
    "chemin_regles_defaut",
    "compiler",
    "creer_router",
]
