"""Pure-Améthyste — mémoire et historique (chantier C3).

La mémoire du harness : archives froides JSONL append-only (une par
session, flush par événement), base de contexte locale SQLite (faits,
idempotents sur le contenu), enrichissement de contexte en session,
export « chat » Markdown sur demande.

Architecture : API Python interne — le paquet est importé par le noyau,
aucun réseau. Schémas documentés dans docs/memoire.md.
"""

from .api import Memoire
from .archives import Archives
from .chat import exporter
from .contexte import BaseFaits, mots_cles
from .erreurs import ErreurMemoire, SessionInconnue
from .extracteur import extraire_fait
from .schema import Evenement, Fait, maintenant, normaliser

__version__ = "0.1.0"

__all__ = [
    "Archives",
    "BaseFaits",
    "ErreurMemoire",
    "Evenement",
    "Fait",
    "Memoire",
    "SessionInconnue",
    "exporter",
    "extraire_fait",
    "maintenant",
    "mots_cles",
    "normaliser",
]
