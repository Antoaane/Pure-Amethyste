"""API HTTP du module politique (C2) : actions en attente.

Endpoints (contrat C2 n°7) :
- `GET  /v1/pending`              : actions en attente (app + future interface) ;
- `POST /v1/pending/{id}/confirm` : confirme — validée pour TOUTES les surfaces ;
- `POST /v1/pending/{id}/deny`    : refuse.

Le routeur est monté par le noyau (port 8000) : toutes les surfaces
(téléphone, tablette, futur web) frappent le même magasin — une action
confirmée depuis un appareil disparaît de la liste de tous les appareils.

Codes : 404 action inconnue ; 410 expirée (abandonnée à la fin du TTL,
jamais exécutée) ; 409 déjà tranchée.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import journal
from .actions import MagasinActions


class CorpsSurface(BaseModel):
    """Surface qui tranche (optionnelle, à but de traçabilité)."""

    surface: str | None = None


def creer_router(magasin: MagasinActions) -> APIRouter:
    """Routeur des actions en attente, branché sur le magasin donné."""
    router = APIRouter()

    @router.get("/v1/pending")
    async def lister_actions() -> dict:
        # champs exacts de la spec C2 (cree_le reste interne au magasin)
        return {
            "en_attente": [
                a.model_dump(mode="json", exclude={"cree_le"}) for a in magasin.lister()
            ]
        }

    @router.post("/v1/pending/{ident}/confirm")
    async def confirmer_action(ident: str, corps: CorpsSurface | None = None) -> dict:
        surface = corps.surface if corps is not None else None
        resultat = magasin.confirmer(ident, surface)
        if not resultat.ok:
            _echec(resultat)
        journal.evenement("pending_confirmee", id=ident, surface=surface)
        return {"id": ident, "statut": resultat.statut, "surface": surface}

    @router.post("/v1/pending/{ident}/deny")
    async def refuser_action(ident: str, corps: CorpsSurface | None = None) -> dict:
        surface = corps.surface if corps is not None else None
        resultat = magasin.refuser(ident, surface)
        if not resultat.ok:
            _echec(resultat)
        journal.evenement("pending_refusee", id=ident, surface=surface)
        return {"id": ident, "statut": resultat.statut, "surface": surface}

    return router


def _echec(resultat) -> None:
    if resultat.statut == "inconnue":
        raise HTTPException(status_code=404, detail=resultat.raison)
    if resultat.statut == "expiree":
        raise HTTPException(status_code=410, detail=resultat.raison)
    raise HTTPException(status_code=409, detail=resultat.raison)
