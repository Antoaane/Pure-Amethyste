"""Tests unitaires du routeur et de la matrice avec fournisseurs mockés."""

import asyncio

import pytest

from noyau.config import Config, ConfigFournisseur
from noyau.confirmations import GestionnaireConfirmations
from noyau.decision import Decision
from noyau.politique import PolitiqueFactice, Requete
from noyau.router import Routeur, resoudre_fournisseur

from mocks import ProviderMock, ProviderPanne, ProviderPanneApresDebut


def config_test() -> Config:
    return Config(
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
        confirmation_timeout_s=2,
        fournisseurs={n: ConfigFournisseur(nom=n) for n in ("ollama", "tensorx", "mistral")},
    )


def routeur_test(providers, decision_fixe=None, timeout=2) -> Routeur:
    conf = config_test()
    conf.confirmation_timeout_s = timeout
    return Routeur(
        conf,
        providers,
        PolitiqueFactice(decision_fixe),
        GestionnaireConfirmations(timeout),
    )


def requete(texte="bonjour") -> Requete:
    return Requete(session_id="s1", device_id="d1", text=texte)


async def collecter(routeur, req):
    return [e async for e in routeur.traiter(req, {})]


# --- Matrice -------------------------------------------------------------

@pytest.mark.parametrize("decision,attendu", [
    (Decision(sensible=True), "tensorx"),
    (Decision(sensible=False, lourd=True, donnee="D1"), "mistral"),
    (Decision(sensible=False, lourd=True, donnee="D3"), "ollama"),  # D3 trop sensible pour Mistral
    (Decision(sensible=False, lourd=False), "ollama"),
])
def test_matrice_route_vers_le_bon_fournisseur(decision, attendu):
    assert resoudre_fournisseur(decision, config_test().matrice) == attendu


def test_garde_strict_force_le_fournisseur():
    """Une garde strict ne peut pas être contournée par le contenu de la requête."""
    d = Decision(sensible=False, lourd=True, donnee="D1", fournisseur_force="tensorx")
    assert resoudre_fournisseur(d, config_test().matrice) == "tensorx"


def test_au_doute_defaut_prive_local():
    d = Decision(sensible=False, lourd=True, donnee="D2")
    matrice = {"regles": [{"nom": "sensible", "quand": {"sensible": True}, "fournisseur": "tensorx"}], "defaut": "ollama"}
    assert resoudre_fournisseur(d, matrice) == "ollama"


# --- Routage nominal ------------------------------------------------------

@pytest.mark.asyncio
async def test_requete_sensible_vers_tensorx():
    tensorx = ProviderMock("tensorx")
    r = routeur_test({"ollama": ProviderMock("ollama"), "tensorx": tensorx, "mistral": ProviderMock("mistral")},
                     decision_fixe=Decision(sensible=True))
    events = await collecter(r, requete("mot de passe"))
    assert tensorx.appels, "tensorx aurait dû être appelé"
    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert "[tensorx]" in tokens
    assert events[-1] == {"type": "done", "fournisseur": "tensorx"}


@pytest.mark.asyncio
async def test_requete_lourde_non_sensible_vers_mistral():
    mistral = ProviderMock("mistral")
    r = routeur_test({"ollama": ProviderMock("ollama"), "tensorx": ProviderMock("tensorx"), "mistral": mistral},
                     decision_fixe=Decision(sensible=False, lourd=True, donnee="D1"))
    events = await collecter(r, requete("résume ce document"))
    assert mistral.appels
    assert events[-1]["fournisseur"] == "mistral"


# --- Fallback avec confirmation -------------------------------------------

@pytest.mark.asyncio
async def test_panne_emet_pending_confirmation_pas_de_bascule_silencieuse():
    tensorx = ProviderPanne("tensorx")
    mistral = ProviderMock("mistral")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"), "tensorx": tensorx, "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True)), conf)

    events: list[dict] = []
    tache = asyncio.create_task(collecter(r, requete()))
    # Laisse le temps au flux d'atteindre la panne et d'émettre la confirmation.
    confirmation = None
    while confirmation is None:
        await asyncio.sleep(0.01)
        confirmation = next((c for c in conf._en_attente.values()), None)
        if tache.done():
            break
    assert confirmation is not None, "une confirmation aurait dû être créée"
    # Le fournisseur suivant n'est PAS appelé avant confirmation.
    assert mistral.appels == []
    # On confirme : la bascule vers le fournisseur suivant a lieu.
    conf.resoudre(confirmation.id, True)
    events = await tache
    assert any(e["type"] == "pending_confirmation" and e["confirmation_type"] == "fallback_bascule" for e in events)
    assert mistral.appels, "après confirmation, le fournisseur suivant est appelé"
    assert events[-1]["fournisseur"] == "mistral"


@pytest.mark.asyncio
async def test_refus_de_confirmation_arrete_sans_bascule():
    mistral = ProviderMock("mistral")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"), "tensorx": ProviderPanne("tensorx"), "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True)), conf)

    async def refuser():
        while not conf._en_attente:
            await asyncio.sleep(0.01)
        ident = next(iter(conf._en_attente))
        conf.resoudre(ident, False)

    tache = asyncio.create_task(collecter(r, requete()))
    await refuser()
    events = await tache
    assert mistral.appels == [], "refus => jamais d'appel au fournisseur suivant"
    assert any(e["type"] == "error" and "fallback_refuse" in e["message"] for e in events)
    assert events[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_timeout_de_confirmation():
    mistral = ProviderMock("mistral")
    conf = GestionnaireConfirmations(1)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"), "tensorx": ProviderPanne("tensorx"), "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True)), conf)
    events = await collecter(r, requete())
    assert mistral.appels == []
    assert any(e["type"] == "error" and "confirmation_timeout" in e["message"] for e in events)


@pytest.mark.asyncio
async def test_panne_de_tous_les_fournisseurs():
    providers = {
        "ollama": ProviderPanne("ollama"),
        "tensorx": ProviderPanne("tensorx"),
        "mistral": ProviderPanne("mistral"),
    }
    conf = GestionnaireConfirmations(1)
    r = Routeur(config_test(), providers, PolitiqueFactice(Decision(sensible=True)), conf)

    async def tout_accepter():
        while True:
            en_attente = list(conf._en_attente)
            if en_attente:
                conf.resoudre(en_attente[0], True)
            await asyncio.sleep(0.01)
            if tache.done():
                return

    tache = asyncio.create_task(collecter(r, requete()))
    await tout_accepter()
    events = await tache
    assert events[-1]["type"] == "done"
    # La chaîne entière a été essayée : la dernière panne n'a plus de suivant.
    erreurs = [e["message"] for e in events if e["type"] == "error"]
    assert any("fournisseur_indisponible:ollama" in m for m in erreurs)
    assert len(erreurs) == 1  # un seul message d'erreur terminal
    confirmations = [e for e in events if e["type"] == "pending_confirmation"]
    assert len(confirmations) == 2  # tensorx->mistral, puis mistral->ollama


@pytest.mark.asyncio
async def test_panne_en_cours_de_streaming():
    """Pancute après des tokens partiels : confirmation puis reprise propre."""
    mistral = ProviderMock("mistral", ["[mistral] complet "])
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"),
                 "tensorx": ProviderPanneApresDebut("tensorx"),
                 "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True)), conf)

    async def confirmer():
        while not conf._en_attente:
            await asyncio.sleep(0.01)
        conf.resoudre(next(iter(conf._en_attente)), True)

    tache = asyncio.create_task(collecter(r, requete()))
    await confirmer()
    events = await tache
    tokens = "".join(e.get("text", "") for e in events if e["type"] == "token")
    assert "[tensorx] début" in tokens
    assert "[mistral] complet" in tokens
    assert events[-1]["fournisseur"] == "mistral"
