"""Décision rendue par le moteur de politique (C2), consommée par le noyau."""

from dataclasses import dataclass, field

NIVEAUX_D = ("D0", "D1", "D2", "D3")
NIVEAUX_A = ("A0", "A1", "A2", "A3")
NIVEAUX_T = ("T0", "T1", "T2", "T3")
NIVEAUX_AXES = {"donnee": NIVEAUX_D, "action": NIVEAUX_A, "destination": NIVEAUX_T}


@dataclass
class Decision:
    """Sortie de politique(requête, contexte) -> décision.

    Axes de classification D/A/T, niveau de confirmation C0-C3, et attributs
    de routage utilisés par la matrice d'inférence.
    """

    donnee: str = "D0"          # D0-D3
    action: str = "A0"           # A0-A3
    destination: str = "T0"      # T0-T3
    confirmation: str = "C0"      # C0-C3
    sensible: bool = False
    lourd: bool = False
    # Garde mécanique issue d'une règle strict : force le routage vers un
    # fournisseur. Ne peut jamais être contournée par le contenu de la requête.
    fournisseur_force: str | None = None
    # Contrainte de fallback remplie par C2 : liste blanche de fournisseurs
    # autorisés à traiter CETTE requête (fournisseur principal compris).
    # None = pas de restriction au-delà de la matrice. Le routeur filtre
    # la séquence entière : une requête sensible avec fallback_autorise ne
    # peut jamais aboutir à un fournisseur hors liste, même après
    # confirmations successives.
    fallback_autorise: list[str] | None = None
    regle: str | None = field(default=None)

    def niveau(self, axe: str) -> int:
        val = getattr(self, axe)
        return int(val[1]) if val and val[1:].isdigit() else 0
