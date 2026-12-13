"""Tests de l'API HTTP : SSE de bout en bout, confirmations, config à chaud."""

import asyncio
import json

import httpx
import pytest

from noyau.api import creer_app
from noyau.config import Config, ConfigFournisseur
from noyau.politique import PolitiqueFactice, Decision

from mocks import ProviderMock, ProviderPanne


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
        fournisseurs={n: ConfigFournisseur(nom=n) for n in ("ollama", "tensorx", "mistral")},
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
    mistral = ProviderMock("mistral", ["réponse de secours"])
    app = app_test({
        "ollama": ProviderMock("ollama"),
        "tensorx": ProviderPanne("tensorx"),
        "mistral": mistral,
    }, decision_fixe=Decision(sensible=True), timeout=10)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def confirder_des_que_emis():
        while True:
            rep = await client.get("/v1/confirmations")
            en_attente = rep.json()["en_attente"]
            if en_attente:
                ident = en_attente[0]["id"]
                assert en_attente[0]["type"] == "fallback_bascule"
                r = await client.post(f"/v1/confirmations/{ident}", json={"accepte": True})
                assert r.status_code == 200
                return
            await asyncio.sleep(0.01)

    confirmation = asyncio.create_task(confirder_des_que_emis())
    rep = await client.post("/v1/requests", json=CORPS)
    await confirmation
    events = parse_evenements(rep.text)
    pc = next(e for e in events if e["type"] == "pending_confirmation")
    assert pc["payload"]["depuis"] == "tensorx"
    assert pc["payload"]["vers"] == "mistral"
    assert any(e["type"] == "token" and "secours" in e["text"] for e in events)
    assert events[-1]["fournisseur"] == "mistral"
    # Confirmation inconnue => 404
    rep = await client.post("/v1/confirmations/xxx", json={"accepte": True})
    assert rep.status_code == 404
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
