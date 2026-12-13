"""API HTTP du noyau : POST /v1/requests (SSE), /v1/confirmations, /healthz,
et configuration à chaud du modèle de routage Ollama."""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .config import Config, charger_config
from .confirmations import GestionnaireConfirmations
from .politique import MoteurPolitique, PolitiqueFactice, Requete, moteur_depuis_mode
from .providers import LiteLLMProvider
from .router import Routeur

CHEMIN_CONFIG_DEFAUT = Path(__file__).resolve().parents[2] / "config" / "config.yaml"


class CorpsRequete(BaseModel):
    session_id: str
    device_id: str
    text: str
    locale: str = "fr-FR"
    contexte: dict | None = None


class CorpsConfirmation(BaseModel):
    accepte: bool


class CorpsConfigRoutage(BaseModel):
    model: str | None = None
    keep_alive: str | None = None


def creer_app(
    config: Config | None = None,
    politique: MoteurPolitique | None = None,
    providers: dict | None = None,
    chemin_config: str | Path = CHEMIN_CONFIG_DEFAUT,
) -> FastAPI:
    app = FastAPI(title="Pure-Améthyste — noyau", version="0.1.0")
    if config is None:
        config = charger_config(chemin_config)
    if politique is None:
        politique = moteur_depuis_mode(config.politique_mode)
    if providers is None:
        providers = {
            nom: LiteLLMProvider(conf)
            for nom, conf in config.fournisseurs.items()
        }
    confirmations = GestionnaireConfirmations(config.confirmation_timeout_s)
    routeur = Routeur(config, providers, politique, confirmations)

    def _sse(event: dict) -> str:
        return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok", "ollama_model": config.fournisseurs["ollama"].model}

    @app.post("/v1/requests")
    async def requetes(corps: CorpsRequete) -> StreamingResponse:
        requete = Requete(
            session_id=corps.session_id,
            device_id=corps.device_id,
            text=corps.text,
            locale=corps.locale,
        )

        async def flux():
            async for event in routeur.traiter(requete, corps.contexte):
                yield _sse(event)

        return StreamingResponse(
            flux(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/v1/confirmations/{ident}")
    async def confirmer(ident: str, corps: CorpsConfirmation) -> dict:
        if not confirmations.resoudre(ident, corps.accepte):
            raise HTTPException(status_code=404, detail="confirmation inconnue ou déjà tranchée")
        return {"id": ident, "accepte": corps.accepte}

    @app.get("/v1/confirmations")
    async def confirmations_en_attente() -> dict:
        return {
            "en_attente": [
                {"id": c.id, "type": c.type, "payload": c.payload}
                for c in confirmations._en_attente.values()
            ]
        }

    @app.get("/v1/config/routing")
    async def lire_routage() -> dict:
        ollama = config.fournisseurs["ollama"]
        return {
            "ollama_model": ollama.model,
            "keep_alive": ollama.keep_alive,
            "chaine_fallback": config.chaine_fallback,
        }

    @app.put("/v1/config/routing")
    async def modifier_routage(corps: CorpsConfigRoutage) -> dict:
        """Changement à chaud : prend effet à la requête suivante, sans redémarrage."""
        ollama = config.fournisseurs["ollama"]
        if corps.model:
            ollama.model = corps.model
        if corps.keep_alive:
            ollama.keep_alive = corps.keep_alive
        return await lire_routage()

    app.state.config = config
    app.state.routeur = routeur
    app.state.confirmations = confirmations
    return app


app = creer_app()
