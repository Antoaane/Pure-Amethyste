"""Interface avec le moteur de politique (C2) et politique factice de repli.

Le noyau appelle `politique.requete_vers_decision(requete, contexte)` et
respecte la décision rendue. Tant que C2 n'est pas livré, une politique
factice déterministe sert de repli pour le développement et les tests.
"""

from dataclasses import dataclass

from .decision import Decision

MOTS_SENSIBLES = (
    "mot de passe", "code", "banque", "santé", "médical", "adresse",
    "argent", "facture", "domotique", "caméra",
)
MOTS_LOURDS = ("résume", "analyse", "traduis", "rédige", "rapport", "compare")


@dataclass
class Requete:
    session_id: str
    device_id: str
    text: str
    locale: str = "fr-FR"


class MoteurPolitique:
    """Contrat attendu de C2 : politique(requête, contexte) -> décision."""

    def requete_vers_decision(self, requete: Requete, contexte: dict) -> Decision:
        raise NotImplementedError


class PolitiqueFactice(MoteurPolitique):
    """Politique de repli déterministe, configurable pour les tests."""

    def __init__(self, decision_fixe: Decision | None = None) -> None:
        self.decision_fixe = decision_fixe

    def requete_vers_decision(self, requete: Requete, contexte: dict) -> Decision:
        if self.decision_fixe is not None:
            return self.decision_fixe
        texte = requete.text.lower()
        sensible = any(m in texte for m in MOTS_SENSIBLES)
        lourd = any(m in texte for m in MOTS_LOURDS) and not sensible
        return Decision(
            donnee="D2" if sensible else "D1",
            action="A1",
            destination="T1",
            confirmation="C1" if sensible else "C0",
            sensible=sensible,
            lourd=lourd,
        )


def moteur_depuis_mode(mode: str) -> MoteurPolitique:
    if mode == "factice":
        return PolitiqueFactice()
    raise ValueError(f"Mode de politique inconnu : {mode!r} (C2 non encore intégré)")
