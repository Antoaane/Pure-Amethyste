"""Actions en attente (C2) : cycle de vie, TTL, confirmation multi-surfaces.

Objet (spec n°6) : {id, type, payload, niveau_confirmation,
surfaces_notifiees, ttl, expire_le}. Le TTL est configurable par type
d'action (section `actions` de la politique YAML).

Invariants :
- une action n'est JAMAIS exécutée avant confirmation ;
- à la fin du TTL, expiration silencieuse : l'action est abandonnée,
  jamais exécutée, aucune notification ; l'API la signale simplement
  comme expirée à quiconque la sollicite ensuite ;
- une action confirmée/refusée depuis N'IMPORTE QUELLE surface est
  validée pour toutes : le magasin est unique, les statuts sont globaux
  (test multi-surfaces : test_actions.py).

Stockage : en mémoire, avec un point d'extension propre
(`MagasinActions`) pour une future persistance (liberté laissée par le
chantier).
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from . import journal


class StatutAction(str, Enum):
    EN_ATTENTE = "en_attente"
    CONFIRMEE = "confirmee"
    REFUSEE = "refusee"
    EXPIREE = "expiree"


class ActionEnAttente(BaseModel):
    """Action en attente de confirmation, exactement les champs de la spec."""

    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    payload: dict = Field(default_factory=dict)
    niveau_confirmation: str
    surfaces_notifiees: list[str] = Field(default_factory=list)
    ttl: int = Field(ge=0)  # secondes
    expire_le: datetime
    cree_le: datetime


class ResultatTranchage(NamedTuple):
    """Résultat d'un confirm/deny : ok + statut + raison (message API)."""

    ok: bool
    statut: str
    raison: str | None


@dataclass
class _Entree:
    action: ActionEnAttente
    statut: StatutAction = StatutAction.EN_ATTENTE
    surface: str | None = None  # surface qui a tranché
    tranchnee_le: datetime | None = None
    future: "asyncio.Future[bool] | None" = None


class MagasinActions:
    """Magasin unique des actions en attente, TTL par type d'action."""

    def __init__(self, ttl_par_type: dict[str, int] | None = None, ttl_defaut: int = 120) -> None:
        self.ttl_par_type: dict[str, int] = dict(ttl_par_type or {})
        self.ttl_defaut = ttl_defaut
        self._entrees: dict[str, _Entree] = {}

    @classmethod
    def depuis_compilee(cls, compilee) -> "MagasinActions":
        """TTL par type depuis la politique compilée (actions.types.*.ttl_s,
        sinon actions.ttl_defaut_s)."""
        ttls = {
            type_: (config.ttl_s if config.ttl_s is not None else compilee.ttl_defaut_s)
            for type_, config in compilee.actions.items()
        }
        return cls(ttls, compilee.ttl_defaut_s)

    # ── Création ────────────────────────────────────────────────────────────

    def creer(
        self,
        type_: str,
        payload: dict,
        niveau_confirmation: str,
        surfaces_notifiees: list[str] | None = None,
    ) -> ActionEnAttente:
        """Crée une action en attente. TTL du type, sinon TTL par défaut."""
        ttl = self.ttl_par_type.get(type_, self.ttl_defaut)
        maintenant = datetime.now(UTC)
        action = ActionEnAttente(
            id=uuid.uuid4().hex,
            type=type_,
            payload=dict(payload),
            niveau_confirmation=niveau_confirmation,
            surfaces_notifiees=list(surfaces_notifiees or []),
            ttl=ttl,
            expire_le=maintenant + timedelta(seconds=ttl),
            cree_le=maintenant,
        )
        self._entrees[action.id] = _Entree(action=action)
        journal.evenement(
            "action_creee",
            id=action.id,
            type=type_,
            niveau_confirmation=niveau_confirmation,
            ttl=ttl,
            surfaces_notifiees=action.surfaces_notifiees,
        )
        return action

    # ── Consultation ────────────────────────────────────────────────────────

    def lister(self) -> list[ActionEnAttente]:
        """Actions EN ATTENTE, pour l'app et la future interface. Les
        expirées disparaissent silencieusement (jamais exécutées)."""
        self._purger_expirees()
        return [e.action for e in self._entrees.values() if e.statut == StatutAction.EN_ATTENTE]

    def obtenir(self, ident: str) -> ActionEnAttente | None:
        """Action en attente par id (None si inconnue, tranchée ou expirée)."""
        entree = self._entree(ident)
        if entree is None or entree.statut != StatutAction.EN_ATTENTE:
            return None
        return entree.action

    # ── Tranchage (depuis n'importe quelle surface) ──────────────────────────

    def confirmer(self, ident: str, surface: str | None = None) -> ResultatTranchage:
        return self._trancher(ident, StatutAction.CONFIRMEE, surface)

    def refuser(self, ident: str, surface: str | None = None) -> ResultatTranchage:
        return self._trancher(ident, StatutAction.REFUSEE, surface)

    def _trancher(
        self, ident: str, statut_final: StatutAction, surface: str | None
    ) -> ResultatTranchage:
        entree = self._entree(ident)
        if entree is None:
            return ResultatTranchage(False, "inconnue", "action inconnue")
        if entree.statut == StatutAction.EXPIREE:
            return ResultatTranchage(
                False,
                "expiree",
                "action expirée : abandonnée à la fin du TTL, jamais exécutée",
            )
        if entree.statut != StatutAction.EN_ATTENTE:
            return ResultatTranchage(
                False,
                entree.statut.value,
                f"action déjà tranchée ({entree.statut.value})",
            )
        entree.statut = statut_final
        entree.surface = surface
        entree.tranchnee_le = datetime.now(UTC)
        if entree.future is not None and not entree.future.done():
            entree.future.set_result(statut_final == StatutAction.CONFIRMEE)
        journal.evenement(
            "action_confirmee" if statut_final == StatutAction.CONFIRMEE else "action_refusee",
            id=ident,
            type=entree.action.type,
            surface=surface,
        )
        return ResultatTranchage(True, statut_final.value, None)

    # ── Attente asynchrone (orchestrateurs futurs : noyau, C7...) ────────────

    async def attendre(self, action: ActionEnAttente | str) -> bool | None:
        """True (confirmée) / False (refusée) / None (expirée silencieusement).

        Ne débloque qu'à la réponse d'UNE surface quelconque, ou à
        l'expiration — l'abandon n'exécute jamais l'action.
        """
        ident = action.id if isinstance(action, ActionEnAttente) else action
        entree = self._entree(ident)
        if entree is None:
            return None
        if entree.statut == StatutAction.CONFIRMEE:
            return True
        if entree.statut == StatutAction.REFUSEE:
            return False
        if entree.statut == StatutAction.EXPIREE:
            return None
        if entree.future is None:
            entree.future = asyncio.get_running_loop().create_future()
        restant = (entree.action.expire_le - datetime.now(UTC)).total_seconds()
        try:
            return await asyncio.wait_for(entree.future, timeout=max(restant, 0.0))
        except TimeoutError:
            # expiration silencieuse : abandon, jamais d'exécution
            if entree.statut == StatutAction.EN_ATTENTE:
                entree.statut = StatutAction.EXPIREE
                entree.tranchnee_le = datetime.now(UTC)
                journal.evenement("action_expiree", id=ident, type=entree.action.type)
            return None

    # ── Internes ─────────────────────────────────────────────────────────────

    def _entree(self, ident: str) -> _Entree | None:
        self._purger_expirees()
        return self._entrees.get(ident)

    def _purger_expirees(self) -> None:
        """Fait expirer, silencieusement, toute action dont le TTL est fini :
        statut `expiree`, abandonnée, jamais exécutée. Ne touche pas aux
        futures des attendre() en cours (leur wait_for gère son timeout)."""
        maintenant = datetime.now(UTC)
        for entree in self._entrees.values():
            if entree.statut == StatutAction.EN_ATTENTE and entree.action.expire_le <= maintenant:
                entree.statut = StatutAction.EXPIREE
                entree.tranchnee_le = maintenant
                journal.evenement("action_expiree", id=entree.action.id, type=entree.action.type)
