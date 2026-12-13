"""Tests d'intégration avec Ollama local (marqués `integration`, skippés
si aucun serveur Ollama ne répond sur OLLAMA_BASE_URL)."""

import os
import socket

import httpx
import pytest

from noyau.api import creer_app
from noyau.config import charger_config
from noyau.decision import Decision
from noyau.politique import PolitiqueFactice
from noyau.providers import LiteLLMProvider

BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
MODELE = os.environ.get("OLLAMA_MODEL", "qwen3-4b")


def ollama_disponible() -> bool:
    from urllib.parse import urlparse

    p = urlparse(BASE_URL)
    try:
        with socket.create_connection((p.hostname, p.port or 80), timeout=1):
            return True
    except OSError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not ollama_disponible(), reason="Ollama local indisponible"),
]


@pytest.fixture
def app_ollama():
    from pathlib import Path

    conf = charger_config(Path(__file__).resolve().parents[1] / "config" / "config.yaml")
    conf.fournisseurs["ollama"].base_url = BASE_URL
    conf.fournisseurs["ollama"].model = MODELE
    providers = {"ollama": LiteLLMProvider(conf.fournisseurs["ollama"])}
    return creer_app(config=conf, politique=PolitiqueFactice(Decision()), providers=providers)


@pytest.mark.asyncio
async def test_requete_locale_streaming(app_ollama):
    client = httpx.AsyncClient(app=app_ollama, base_url="http://test", timeout=60)
    rep = await client.post("/v1/requests", json={
        "session_id": "s1", "device_id": "d1",
        "text": "Dis simplement bonjour.", "locale": "fr-FR",
    })
    assert rep.status_code == 200
    assert "event: token" in rep.text
    assert "event: done" in rep.text
    assert "error" not in rep.text
    await client.aclose()
