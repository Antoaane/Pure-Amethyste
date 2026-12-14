"""Service politique autonome : /healthz + actions en attente.

    python -m uvicorn politique.serveur:app --host 0.0.0.0 --port 8001

En déploiement standard, le module est monté DANS le noyau (port 8000) :
le magasin reste unique pour toutes les surfaces. Ce service autonome
sert au développement, aux tests et à la future interface web.

Au démarrage, la politique est chargée et validée : un YAML invalide
fait échouer le démarrage avec un message explicite (spec C2 n°1).
"""

from fastapi import FastAPI

from . import journal
from .actions import MagasinActions
from .api import creer_router
from .compilateur import compiler
from .moteur import MoteurPolitique
from .validateur import charger_politique


def creer_app(
    chemin_regles: str | None = None,
    magasin: MagasinActions | None = None,
) -> FastAPI:
    """Construit l'app : la validation de la politique est INTEGREE à la
    construction — elle échoue (donc le service ne démarre pas) si le
    YAML est invalide."""
    journal.configurer()
    politique = charger_politique(chemin_regles)
    compilee = compiler(politique)
    journal.evenement(
        "politique_chargee",
        fichiers=politique.fichiers,
        regles=len(politique.regles),
        gardes=len(compilee.gardes),
        prompts_jugement=len(compilee.prompts),
    )

    app = FastAPI(title="Pure-Améthyste — politique", version="0.1.0")
    if magasin is None:
        magasin = MagasinActions.depuis_compilee(compilee)
    app.include_router(creer_router(magasin))

    @app.get("/healthz")
    async def healthz() -> dict:
        return {
            "status": "ok",
            "regles": len(politique.regles),
            "gardes": len(compilee.gardes),
            "prompts_jugement": len(compilee.prompts),
        }

    app.state.moteur = MoteurPolitique(compilee)
    app.state.magasin = magasin
    return app


app = creer_app()
