"""Démarrage : un YAML invalide fait échouer le démarrage avec un message
explicite (critère d'acceptation C2)."""

import httpx
import pytest
from conftest import POLITIQUE_BASE, ecrire_politique

from politique import ErreurPolitique
from politique.serveur import creer_app


def test_yaml_invalide_arrete_le_demarrage(tmp_path):
    chemin = ecrire_politique(tmp_path, POLITIQUE_BASE.replace("version: 1", "version: 2"))
    with pytest.raises(ErreurPolitique) as excinfo:
        creer_app(chemin_regles=str(chemin))
    message = str(excinfo.value)
    assert "version" in message
    assert str(chemin) in message  # message explicite : le fichier est nommé


def test_yaml_illisible_arrete_le_demarrage(tmp_path):
    chemin = ecrire_politique(tmp_path, "regles: [non fermé")
    with pytest.raises(ErreurPolitique) as excinfo:
        creer_app(chemin_regles=str(chemin))
    assert "YAML illisible" in str(excinfo.value)


async def test_app_demarre_avec_politique_valide(tmp_path):
    chemin = ecrire_politique(tmp_path, POLITIQUE_BASE)
    app = creer_app(chemin_regles=str(chemin))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        sante = await c.get("/healthz")
        assert sante.status_code == 200
        assert sante.json()["status"] == "ok"
        pending = await c.get("/v1/pending")
        assert pending.status_code == 200
        assert pending.json() == {"en_attente": []}
