"""Spec C1.bis n°8 : API publique du gestionnaire de confirmations
(lister(), expire_le) — plus d'accès à _en_attente depuis l'API."""

from datetime import datetime, timedelta

import pytest

from noyau.confirmations import GestionnaireConfirmations


@pytest.mark.asyncio
async def test_lister_vide_au_demarrage():
    assert GestionnaireConfirmations(120).lister() == []


@pytest.mark.asyncio
async def test_lister_expose_id_type_payload_expire_le():
    g = GestionnaireConfirmations(120)
    conf = g.creer("fallback_bascule", {"depuis": "tensorx", "vers": "ollama"})
    entrees = g.lister()
    assert len(entrees) == 1
    entree = entrees[0]
    assert entree["id"] == conf.id
    assert entree["type"] == "fallback_bascule"
    assert entree["payload"] == {"depuis": "tensorx", "vers": "ollama"}
    # expire_le : ISO 8601 UTC, = création + timeout.
    expire = datetime.fromisoformat(entree["expire_le"])
    assert expire - conf.cree_a == timedelta(seconds=120)


@pytest.mark.asyncio
async def test_lister_reflete_les_resolutions():
    g = GestionnaireConfirmations(5)
    conf = g.creer("action", {})
    assert len(g.lister()) == 1
    assert g.resoudre(conf.id, False) is True
    # résolue : n'apparaît plus dans la liste, même sans attendre en cours
    assert g.lister() == []
    # une confirmation déjà tranchée ne peut pas être re-tranchée
    assert g.resoudre(conf.id, True) is False


@pytest.mark.asyncio
async def test_attendre_recoit_la_reponse_apres_pop():
    """Le retrait dans resoudre() ne casse pas l'attente du routeur."""
    g = GestionnaireConfirmations(5)
    conf = g.creer("fallback_bascule", {"vers": "ollama"})
    g.resoudre(conf.id, True)
    assert await g.attendre(conf) is True
    assert g.lister() == []
