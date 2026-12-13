"""Spec C1.bis n°6 : chaque requête produit des lignes de log JSON
(une par événement) avec décision, fournisseur et latence."""

import asyncio
import json
import logging

import pytest
from conftest import collecter, config_test, requete, routeur_test
from mocks import ProviderMock, ProviderPanne

from noyau.confirmations import GestionnaireConfirmations
from noyau.decision import Decision
from noyau.politique import PolitiqueFactice
from noyau.router import Routeur


def lignes(caplog) -> list[dict]:
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "noyau"]


@pytest.mark.asyncio
async def test_chaque_requete_produit_une_ligne_json_avec_decision_et_fournisseur(caplog):
    with caplog.at_level(logging.INFO, logger="noyau"):
        r = routeur_test(
            {"ollama": ProviderMock("ollama"), "tensorx": ProviderMock("tensorx"),
             "mistral": ProviderMock("mistral")},
            decision_fixe=Decision(donnee="D1", action="A2", destination="T1"),
        )
        events = await collecter(r, requete())

    assert events[-1] == {"type": "done", "fournisseur": "ollama"}
    journal = lignes(caplog)
    noms = [l["evenement"] for l in journal]
    assert "requete_recue" in noms
    assert "decision" in noms
    assert "fournisseur_choisi" in noms

    terminees = [l for l in journal if l["evenement"] == "requete_terminee"]
    assert len(terminees) == 1, "exactement une ligne de fin par requête"
    l = terminees[0]
    assert l["statut"] == "done"
    assert l["fournisseur"] == "ollama"
    assert (l["donnee"], l["action"], l["destination"]) == ("D1", "A2", "T1")
    assert l["duree_ms"] >= 0
    # chaque ligne est du JSON valide et porte un timestamp ISO 8601 UTC
    assert all("ts" in l for l in journal)
    assert all("T" in l["ts"] for l in journal)


@pytest.mark.asyncio
async def test_journal_panne_et_confirmations(caplog):
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"), "tensorx": ProviderPanne("tensorx"),
                 "mistral": ProviderMock("mistral")},
                PolitiqueFactice(Decision(sensible=True)), conf)

    with caplog.at_level(logging.INFO, logger="noyau"):
        async def confirmer():
            while not conf._en_attente:
                await asyncio.sleep(0.01)
            conf.resoudre(next(iter(conf._en_attente)), True)

        tache = asyncio.create_task(collecter(r, requete()))
        await confirmer()
        await tache

    journal = lignes(caplog)
    noms = [l["evenement"] for l in journal]
    assert "panne_fournisseur" in noms
    assert "confirmation_demandee" in noms
    assert "confirmation_acceptee" in noms
    panne = next(l for l in journal if l["evenement"] == "panne_fournisseur")
    assert panne["fournisseur"] == "tensorx" and panne["raison"]
    demandee = next(l for l in journal if l["evenement"] == "confirmation_demandee")
    assert demandee["depuis"] == "tensorx" and demandee["vers"] == "ollama"


@pytest.mark.asyncio
async def test_journal_confirmation_refusee_et_expiree(caplog):
    with caplog.at_level(logging.INFO, logger="noyau"):
        # refus
        conf = GestionnaireConfirmations(2)
        r = Routeur(config_test(),
                    {"ollama": ProviderMock("ollama"), "tensorx": ProviderPanne("tensorx"),
                     "mistral": ProviderMock("mistral")},
                    PolitiqueFactice(Decision(sensible=True)), conf)

        async def refuser():
            while not conf._en_attente:
                await asyncio.sleep(0.01)
            conf.resoudre(next(iter(conf._en_attente)), False)

        tache = asyncio.create_task(collecter(r, requete()))
        await refuser()
        await tache
        # expiration (aucune réponse)
        r2 = Routeur(config_test(),
                     {"ollama": ProviderMock("ollama"), "tensorx": ProviderPanne("tensorx"),
                      "mistral": ProviderMock("mistral")},
                     PolitiqueFactice(Decision(sensible=True)), GestionnaireConfirmations(1))
        await collecter(r2, requete())

    noms = [l["evenement"] for l in lignes(caplog)]
    assert "confirmation_refusee" in noms
    assert "confirmation_expiree" in noms
