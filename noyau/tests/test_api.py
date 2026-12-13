"""Tests de l'API HTTP : SSE de bout en bout, confirmations, config à chaud."""

import asyncio
import json
import sys

import httpx
import pytest
from mocks import ProviderMock, ProviderPanne, creer_litellm_espion

from noyau.api import creer_app
from noyau.config import Config, ConfigFournisseur
from noyau.politique import Decision, PolitiqueFactice
from noyau.providers import LiteLLMProvider


def app_test(providers, decision_fixe=None, timeout=2):
    conf = Config(
        matrice={
            "regles": [
                {"nom": "sensible", "quand": {"sensible": True}, "fournisseur": "tensorx"},
                {"nom": "lourd", "quand": {"sensible": False, "lourd": True, "donnee_max": "D1"},
                 "fournisseur": "mistral"},
                {"nom": "defaut", "quand": {}, "fournisseur": "ollama"},
            ],
            "defaut": "ollama",
        },
        chaine_fallback=["tensorx", "mistral", "ollama"],
        confirmation_timeout_s=timeout,
        fournisseurs={
            "ollama": ConfigFournisseur(nom="ollama", prive_seulement=True),
            "tensorx": ConfigFournisseur(nom="tensorx", prive_seulement=True),
            "mistral": ConfigFournisseur(nom="mistral", prive_seulement=False),
        },
    )
    return creer_app(config=conf, politique=PolitiqueFactice(decision_fixe), providers=providers)


def parse_evenements(texte: str) -> list[dict]:
    events = []
    for bloc in texte.split("\n\n"):
        bloc = bloc.strip()
        if not bloc:
            continue
        event = data = None
        for ligne in bloc.splitlines():
            if ligne.startswith("event: "):
                event = ligne[7:].strip()
            elif ligne.startswith("data: "):
                data = ligne[6:]
        if event:
            d = json.loads(data) if data else {}
            d["type"] = event
            events.append(d)
    return events


CORPS = {"session_id": "s1", "device_id": "d1", "text": "bonjour", "locale": "fr-FR"}


@pytest.mark.asyncio
async def test_healthz():
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_test({
        "ollama": ProviderMock("ollama", ["ok"]),
        "tensorx": ProviderMock("tensorx"),
        "mistral": ProviderMock("mistral"),
    })), base_url="http://test")
    rep = await client.get("/healthz")
    assert rep.status_code == 200
    assert rep.json()["status"] == "ok"
    await client.aclose()


@pytest.mark.asyncio
async def test_sse_de_bout_en_bout():
    ollama = ProviderMock("ollama", ["Bonjour ", "Antoine"])
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_test({
        "ollama": ollama, "tensorx": ProviderMock("tensorx"), "mistral": ProviderMock("mistral"),
    })), base_url="http://test")
    rep = await client.post("/v1/requests", json=CORPS)
    assert rep.status_code == 200
    assert rep.headers["content-type"].startswith("text/event-stream")
    events = parse_evenements(rep.text)
    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert tokens == "Bonjour Antoine"
    assert events[-1] == {"type": "done", "fournisseur": "ollama"}
    await client.aclose()


@pytest.mark.asyncio
async def test_sse_fallback_avec_confirmation_via_api():
    ollama = ProviderMock("ollama", ["réponse de secours"])
    app = app_test({
        "ollama": ollama,
        "tensorx": ProviderPanne("tensorx"),
        "mistral": ProviderMock("mistral"),
    }, decision_fixe=Decision(sensible=True), timeout=10)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def confirmer_des_que_emis():
        while True:
            rep = await client.get("/v1/confirmations")
            en_attente = rep.json()["en_attente"]
            if en_attente:
                entree = en_attente[0]
                assert entree["type"] == "fallback_bascule"
                assert entree["expire_le"], "la liste expose expire_le"
                r = await client.post(f"/v1/confirmations/{entree['id']}", json={"accepte": True})
                assert r.status_code == 200
                return
            await asyncio.sleep(0.01)

    confirmation = asyncio.create_task(confirmer_des_que_emis())
    rep = await client.post("/v1/requests", json=CORPS)
    await confirmation
    events = parse_evenements(rep.text)
    pc = next(e for e in events if e["type"] == "pending_confirmation")
    # Requête sensible : la bascule proposée est le privé ollama,
    # jamais mistral (cloud non privé), pourtant suivant dans la chaîne.
    assert pc["payload"]["depuis"] == "tensorx"
    assert pc["payload"]["vers"] == "ollama"
    assert any(e["type"] == "token" and "secours" in e["text"] for e in events)
    assert events[-1]["fournisseur"] == "ollama"
    # Confirmation inconnue => 404
    rep = await client.post("/v1/confirmations/xxx", json={"accepte": True})
    assert rep.status_code == 404
    await client.aclose()


@pytest.mark.asyncio
async def test_sse_token_reset_via_api():
    """Panne en cours de streaming : l'événement token_reset apparaît dans
    le flux SSE avant les tokens du fournisseur de reprise (spec n°7)."""
    from mocks import ProviderPanneApresDebut

    ollama = ProviderMock("ollama", ["réponse complète "])
    app = app_test({
        "ollama": ollama,
        "tensorx": ProviderPanneApresDebut("tensorx"),
        "mistral": ProviderMock("mistral"),
    }, decision_fixe=Decision(sensible=True), timeout=10)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def confirmer_des_que_emis():
        while True:
            rep = await client.get("/v1/confirmations")
            if rep.json()["en_attente"]:
                ident = rep.json()["en_attente"][0]["id"]
                await client.post(f"/v1/confirmations/{ident}", json={"accepte": True})
                return
            await asyncio.sleep(0.01)

    confirmation = asyncio.create_task(confirmer_des_que_emis())
    rep = await client.post("/v1/requests", json=CORPS)
    await confirmation
    events = parse_evenements(rep.text)
    types = [e["type"] for e in events]
    assert "token_reset" in types
    i_reset = types.index("token_reset")
    i_partiel = types.index("token")
    i_reprise = types.index("token", i_partiel + 1)
    assert i_partiel < i_reset < i_reprise, "token_reset entre les tokens partiels et la reprise"
    assert events[i_reprise]["text"].startswith("réponse complète")
    await client.aclose()


@pytest.mark.asyncio
async def test_changement_modele_ollama_a_chaud():
    app = app_test({
        "ollama": ProviderMock("ollama", ["ok"]),
        "tensorx": ProviderMock("tensorx"),
        "mistral": ProviderMock("mistral"),
    })
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    avant = (await client.get("/v1/config/routing")).json()
    assert avant["ollama_model"] == "default"
    rep = await client.put("/v1/config/routing", json={"model": "qwen3-8b", "keep_alive": "2m"})
    assert rep.json()["ollama_model"] == "qwen3-8b"
    # Prend effet sans redémarrage : visible au healthz et au prochain appel.
    sante = (await client.get("/healthz")).json()
    assert sante["ollama_model"] == "qwen3-8b"
    assert app.state.config.fournisseurs["ollama"].keep_alive == "2m"
    await client.aclose()


@pytest.mark.asyncio
async def test_modele_change_a_chaud_utilise_par_la_requete_suivante(monkeypatch):
    """Spec n°1 de bout en bout : après PUT /v1/config/routing, la requête
    SUIVANTE part bien vers le nouveau modèle (provider espion litellm)."""
    espion = creer_litellm_espion(("ok",))
    monkeypatch.setitem(sys.modules, "litellm", espion)

    conf = Config(
        matrice={"regles": [], "defaut": "ollama"},
        chaine_fallback=["tensorx", "mistral", "ollama"],
        confirmation_timeout_s=2,
        fournisseurs={
            "ollama": ConfigFournisseur(nom="ollama", base_url="http://localhost:11434/v1",
                                        model="qwen3-4b", keep_alive="5m", prive_seulement=True),
            "tensorx": ConfigFournisseur(nom="tensorx", prive_seulement=True),
            "mistral": ConfigFournisseur(nom="mistral", prive_seulement=False),
        },
    )
    app = creer_app(config=conf, politique=PolitiqueFactice(Decision()),
                    providers={"ollama": LiteLLMProvider(conf.fournisseurs["ollama"])})
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    rep = await client.put("/v1/config/routing", json={"model": "qwen3-8b", "keep_alive": "2m"})
    assert rep.json()["ollama_model"] == "qwen3-8b"

    rep = await client.post("/v1/requests", json=CORPS)
    events = parse_evenements(rep.text)
    assert events[-1] == {"type": "done", "fournisseur": "ollama"}
    assert espion.appels, "le provider aurait dû appeler litellm"
    assert espion.appels[-1]["model"] == "openai/qwen3-8b", \
        "la requête suivante doit utiliser le NOUVEAU modèle"
    assert espion.appels[-1]["extra_body"] == {"keep_alive": "2m"}
    await client.aclose()
