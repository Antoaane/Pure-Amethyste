"""Gestion des confirmations en attente (bascule de fallback, actions).

Un événement `pending_confirmation` porte un identifiant ; le client
(C6/C7) répond via `POST /v1/confirmations/{id}`. Le noyau n'agit jamais
avant la réponse, ni après expiration du délai.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class ConfirmationEnAttente:
    id: str
    type: str  # "fallback_bascule" | "action"
    payload: dict
    future: "asyncio.Future[bool]"
    cree_a: datetime


class GestionnaireConfirmations:
    def __init__(self, timeout_s: int = 120) -> None:
        self.timeout_s = timeout_s
        self._en_attente: dict[str, ConfirmationEnAttente] = {}

    def creer(self, type_: str, payload: dict) -> ConfirmationEnAttente:
        ident = uuid.uuid4().hex
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        conf = ConfirmationEnAttente(
            id=ident,
            type=type_,
            payload=payload,
            future=future,
            cree_a=datetime.now(timezone.utc),
        )
        self._en_attente[ident] = conf
        return conf

    async def attendre(self, conf: ConfirmationEnAttente) -> bool | None:
        """True/False selon la réponse ; None si délai expiré."""
        try:
            return await asyncio.wait_for(self._attendre_brut(conf), timeout=self.timeout_s)
        except asyncio.TimeoutError:
            return None
        finally:
            self._en_attente.pop(conf.id, None)

    async def _attendre_brut(self, conf: ConfirmationEnAttente) -> bool:
        return await conf.future

    def resoudre(self, ident: str, accepte: bool) -> bool:
        conf = self._en_attente.get(ident)
        if conf is None or conf.future.done():
            return False
        conf.future.set_result(accepte)
        return True

    def get(self, ident: str) -> ConfirmationEnAttente | None:
        return self._en_attente.get(ident)
