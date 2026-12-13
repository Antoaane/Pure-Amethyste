"""Cœur du noyau : évaluation politique -> matrice -> fournisseur -> fallback.

Les gardes de politique s'exécutent avant tout appel de modèle. Quand un
fournisseur échoue, le noyau émet `pending_confirmation` (type
`fallback_bascule`) et n'appelle le fournisseur suivant qu'après
confirmation. Jamais de bascule silencieuse.
"""

import asyncio
from typing import AsyncIterator

from .config import Config
from .confirmations import GestionnaireConfirmations
from .decision import Decision
from .providers import Provider, ProviderError
from .politique import MoteurPolitique, Requete

NIVEAUX_D = ("D0", "D1", "D2", "D3")


def resoudre_fournisseur(decision: Decision, matrice: dict) -> str:
    """Mappe la décision de la politique vers un fournisseur de la matrice.

    Une garde strict (`fournisseur_force`) prime toujours sur la matrice :
    elle ne peut pas être contournée par le contenu de la requête.
    """
    if decision.fournisseur_force:
        return decision.fournisseur_force
    for regle in matrice.get("regles", []):
        quand = regle.get("quand", {})
        if not regle_matche(decision, quand):
            continue
        return regle["fournisseur"]
    return matrice.get("defaut", "ollama")


def regle_matche(decision: Decision, quand: dict) -> bool:
    if "sensible" in quand and decision.sensible is not bool(quand["sensible"]):
        return False
    if "lourd" in quand and decision.lourd is not bool(quand["lourd"]):
        return False
    if "donnee_max" in quand:
        seuil = NIVEAUX_D.index(quand["donnee_max"])
        if decision.donnee not in NIVEAUX_D or NIVEAUX_D.index(decision.donnee) > seuil:
            return False
    return True


class Routeur:
    def __init__(
        self,
        config: Config,
        providers: dict[str, Provider],
        politique: MoteurPolitique,
        confirmations: GestionnaireConfirmations,
    ) -> None:
        self.config = config
        self.providers = providers
        self.politique = politique
        self.confirmations = confirmations

    def sequence(self, principal: str) -> list[str]:
        """Fournisseur principal puis chaîne de fallback, sans doublon."""
        suite = [p for p in self.config.chaine_fallback if p != principal]
        return [principal] + suite

    async def traiter(self, requete: Requete, contexte: dict | None = None) -> AsyncIterator[dict]:
        contexte = contexte or {}
        # Garde : la politique s'exécute avant tout appel de modèle.
        decision = await asyncio.to_thread(
            self.politique.requete_vers_decision, requete, contexte
        )
        principal = resoudre_fournisseur(decision, self.config.matrice)
        fournisseurs = self.sequence(principal)

        for i, nom in enumerate(fournisseurs):
            provider = self.providers.get(nom)
            if provider is None:
                yield _err(f"fournisseur_inconnu:{nom}")
                yield {"type": "done"}
                return
            try:
                async for morceau in provider.stream(requete.text, contexte):
                    yield {"type": "token", "text": morceau}
                yield {"type": "done", "fournisseur": nom}
                return
            except ProviderError as exc:
                reste = fournisseurs[i + 1:]
                if not reste:
                    yield _err(f"fournisseur_indisponible:{nom}: {exc}")
                    yield {"type": "done"}
                    return
                suivant = reste[0]
                conf = self.confirmations.creer(
                    "fallback_bascule",
                    {
                        "depuis": nom,
                        "vers": suivant,
                        "raison": str(exc),
                        "session_id": requete.session_id,
                    },
                )
                yield {
                    "type": "pending_confirmation",
                    "id": conf.id,
                    "confirmation_type": "fallback_bascule",
                    "payload": conf.payload,
                }
                reponse = await self.confirmations.attendre(conf)
                if reponse is None:
                    yield _err("confirmation_timeout")
                    yield {"type": "done"}
                    return
                if not reponse:
                    yield _err("fallback_refuse")
                    yield {"type": "done"}
                    return
                # confirmé : itération suivante => fournisseur suivant


def _err(message: str) -> dict:
    return {"type": "error", "message": message}
