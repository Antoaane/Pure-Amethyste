"""API HTTP des actions en attente : /v1/pending, confirm, deny —
statuts 404/409/410, champs exacts de la spec, multi-surfaces."""

import httpx
import pytest
from fastapi import FastAPI

from politique import MagasinActions
from politique.api import creer_router


def creer_app_test(magasin: MagasinActions) -> FastAPI:
    app = FastAPI()
    app.include_router(creer_router(magasin))
    return app


@pytest.fixture
def magasin() -> MagasinActions:
    return MagasinActions({"mail": 300, "bref": 0}, 120)


async def client(magasin: MagasinActions) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=creer_app_test(magasin))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def test_liste_vide(magasin):
    async with await client(magasin) as c:
        reponse = await c.get("/v1/pending")
        assert reponse.status_code == 200
        assert reponse.json() == {"en_attente": []}


async def test_liste_champs_exact_de_la_spec(magasin):
    magasin.creer("mail", {"brouillon": "Bonjour"}, "C3", ["telephone", "tablette"])
    async with await client(magasin) as c:
        entrees = (await c.get("/v1/pending")).json()["en_attente"]
    assert len(entrees) == 1
    assert set(entrees[0]) == {
        "id", "type", "payload", "niveau_confirmation", "surfaces_notifiees",
        "ttl", "expire_le",
    }
    assert entrees[0]["niveau_confirmation"] == "C3"
    assert entrees[0]["surfaces_notifiees"] == ["telephone", "tablette"]


async def test_confirmee_depuis_un_appareil_disparait_pour_tous(magasin):
    """Une action confirmée via un premier appareil disparaît de la liste
    de tous les appareils (critère d'acceptation C2)."""
    action = magasin.creer("mail", {"brouillon": "Bonjour"}, "C3", ["telephone", "tablette"])

    async with await client(magasin) as telephone, await client(magasin) as tablette:
        # les deux appareils voient l'action en attente
        assert len((await telephone.get("/v1/pending")).json()["en_attente"]) == 1
        assert len((await tablette.get("/v1/pending")).json()["en_attente"]) == 1

        # confirmée depuis le téléphone
        reponse = await telephone.post(
            f"/v1/pending/{action.id}/confirm", json={"surface": "telephone"}
        )
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["id"] == action.id
        assert corps["statut"] == "confirmee"
        assert corps["surface"] == "telephone"

        # ... disparue pour le téléphone ET pour la tablette
        assert (await telephone.get("/v1/pending")).json()["en_attente"] == []
        assert (await tablette.get("/v1/pending")).json()["en_attente"] == []


async def test_deny_refuse_l_action(magasin):
    action = magasin.creer("mail", {"brouillon": "Bonjour"}, "C3")
    async with await client(magasin) as c:
        reponse = await c.post(f"/v1/pending/{action.id}/deny", json={"surface": "web"})
        assert reponse.status_code == 200
        assert reponse.json()["statut"] == "refusee"
        assert (await c.get("/v1/pending")).json()["en_attente"] == []


async def test_corps_optionnel(magasin):
    """Le corps {surface} est optionnel : confirm sans corps fonctionne."""
    action = magasin.creer("mail", {}, "C3")
    async with await client(magasin) as c:
        reponse = await c.post(f"/v1/pending/{action.id}/confirm")
        assert reponse.status_code == 200
        assert reponse.json() == {"id": action.id, "statut": "confirmee", "surface": None}


async def test_action_inconnue_404(magasin):
    async with await client(magasin) as c:
        reponse = await c.post("/v1/pending/abcd/confirm")
        assert reponse.status_code == 404
        assert "action inconnue" in reponse.json()["detail"]


async def test_deja_tranchee_409(magasin):
    action = magasin.creer("mail", {}, "C3")
    magasin.confirmer(action.id, surface="telephone")
    async with await client(magasin) as c:
        reponse = await c.post(f"/v1/pending/{action.id}/confirm")
        assert reponse.status_code == 409
        assert "déjà tranchée" in reponse.json()["detail"]


async def test_expiree_410(magasin):
    """Une action non confirmée expire : l'API la signale comme expirée,
    l'action est abandonnée, jamais exécutée (critère d'acceptation)."""
    action = magasin.creer("bref", {}, "C2")  # TTL 0 : expire immédiatement
    async with await client(magasin) as c:
        # silencieuse : absente de la liste
        assert (await c.get("/v1/pending")).json()["en_attente"] == []
        reponse = await c.post(f"/v1/pending/{action.id}/confirm")
        assert reponse.status_code == 410
        detail = reponse.json()["detail"]
        assert "expirée" in detail
        assert "jamais exécutée" in detail
