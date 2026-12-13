"""Tests unitaires du routeur et de la matrice avec fournisseurs mockés."""

import asyncio

import pytest
from conftest import collecter, config_test, requete, routeur_test
from mocks import ProviderMock, ProviderPanne, ProviderPanneApresDebut

from noyau.confirmations import GestionnaireConfirmations
from noyau.decision import Decision
from noyau.politique import PolitiqueFactice
from noyau.router import Routeur, resoudre_fournisseur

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


MATRICE_AXES = {
    "regles": [
        {"nom": "action_limitee", "quand": {"action_max": "A1"}, "fournisseur": "ollama"},
        {"nom": "destination_interne", "quand": {"destination_max": "T1"}, "fournisseur": "tensorx"},
    ],
    "defaut": "mistral",
}


@pytest.mark.parametrize("decision,attendu", [
    (Decision(action="A0"), "ollama"),
    (Decision(action="A1"), "ollama"),
    (Decision(action="A2"), "tensorx"),                      # A2 > A1 : règle action sautée, T0 <= T1
    (Decision(action="A3", destination="T1"), "tensorx"),    # règle destination
    (Decision(action="A3", destination="T2"), "mistral"),    # au-dessus de tout : défaut
])
def test_matrice_axe_action_et_destination(decision, attendu):
    """Spec C1.bis n°4 : `quand` accepte action_max (A0-A3) et
    destination_max (T0-T3) en plus de donnee_max."""
    assert resoudre_fournisseur(decision, MATRICE_AXES) == attendu


def test_matrice_conditions_combinees():
    """Les trois axes se combinent dans une même règle : la règle ne matche
    que si tous les seuils sont respectés."""
    matrice = {"regles": [
        {"nom": "combine", "quand": {"donnee_max": "D2", "action_max": "A1", "destination_max": "T2"},
         "fournisseur": "tensorx"},
    ], "defaut": "ollama"}
    assert resoudre_fournisseur(Decision(donnee="D2", action="A1", destination="T2"), matrice) == "tensorx"
    assert resoudre_fournisseur(Decision(donnee="D2", action="A2", destination="T2"), matrice) == "ollama"  # action au-dessus
    assert resoudre_fournisseur(Decision(donnee="D3", action="A1", destination="T2"), matrice) == "ollama"  # donnée au-dessus
    assert resoudre_fournisseur(Decision(donnee="D1", action="A0", destination="T3"), matrice) == "ollama"  # destination au-dessus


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


# --- Filtrage de la séquence par la politique (spec n°2) ------------------

def test_sequence_filtrée_selon_la_decision():
    """Sans décision : comportement inchangé. Avec décision : seuls les
    fournisseurs autorisés figurent dans la séquence (principal compris)."""
    r = routeur_test({"ollama": ProviderMock("ollama"), "tensorx": ProviderMock("tensorx"),
                      "mistral": ProviderMock("mistral")})
    assert r.sequence("tensorx") == ["tensorx", "mistral", "ollama"]
    # sensible : seuls les fournisseurs prive_seulement (tensorx, ollama).
    assert r.sequence("tensorx", Decision(sensible=True)) == ["tensorx", "ollama"]
    assert r.sequence("mistral", Decision(sensible=True)) == ["tensorx", "ollama"]
    # fallback_autorise (rempli par C2) : liste blanche stricte.
    assert r.sequence("mistral", Decision(fallback_autorise=["ollama"])) == ["ollama"]
    assert r.sequence("mistral", Decision(sensible=True, fallback_autorise=["ollama"])) == ["ollama"]
    assert r.sequence("mistral", Decision(sensible=True, fallback_autorise=["mistral"])) == []


@pytest.mark.asyncio
async def test_requete_sensible_ne_bascule_que_vers_des_prives():
    """Spec n°2 (acceptation) : une requête sensible dont le fournisseur
    principal tombe ne propose que des fournisseurs privés — jamais Mistral,
    même après confirmations successives."""
    mistral = ProviderMock("mistral")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderPanne("ollama"),
                 "tensorx": ProviderPanne("tensorx"),
                 "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True)), conf)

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
    bascules = [(e["payload"]["depuis"], e["payload"]["vers"])
                for e in events if e["type"] == "pending_confirmation"]
    # La seule bascule proposée est tensorx -> ollama : Mistral, pourtant
    # suivant dans la chaîne de fallback, est filtré par la politique.
    assert bascules == [("tensorx", "ollama")]
    assert mistral.appels == [], "une requête sensible ne doit jamais atteindre Mistral"
    assert any(e["type"] == "error" and "fournisseur_indisponible:ollama" in e["message"]
               for e in events)


@pytest.mark.asyncio
async def test_garde_strict_ne_contourne_pas_la_privacy():
    """Même une garde strict ne peut pas envoyer une requête sensible vers
    un fournisseur non privé : la contrainte prime."""
    mistral = ProviderMock("mistral")
    tensorx = ProviderMock("tensorx")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ProviderMock("ollama"), "tensorx": tensorx, "mistral": mistral},
                PolitiqueFactice(Decision(sensible=True, fournisseur_force="mistral")), conf)
    events = await collecter(r, requete())
    assert tensorx.appels, "le premier fournisseur privé de la chaîne prend le relais"
    assert mistral.appels == []
    assert events[-1]["fournisseur"] == "tensorx"


@pytest.mark.asyncio
async def test_fallback_autorise_filtre_la_sequence():
    """Le champ fallback_autorise (C2 le remplira) restreint les fournisseurs
    autorisés à traiter la requête, principal compris."""
    ollama = ProviderMock("ollama")
    r = routeur_test({"ollama": ollama, "tensorx": ProviderMock("tensorx"), "mistral": ProviderMock("mistral")},
                     decision_fixe=Decision(lourd=True, donnee="D1", fallback_autorise=["ollama"]))
    events = await collecter(r, requete())
    # La matrice donne Mistral (lourd non sensible), mais la décision
    # n'autorise que ollama.
    assert ollama.appels
    assert events[-1] == {"type": "done", "fournisseur": "ollama"}


@pytest.mark.asyncio
async def test_aucun_fournisseur_autorise_termine_en_erreur():
    conf = config_test()
    for f in conf.fournisseurs.values():
        f.prive_seulement = False
    r = Routeur(conf, {"ollama": ProviderMock("ollama")}, PolitiqueFactice(Decision(sensible=True)),
                GestionnaireConfirmations(1))
    events = await collecter(r, requete())
    assert any(e["type"] == "error" and e["message"] == "aucun_fournisseur_autorise" for e in events)
    assert events[-1]["type"] == "done"


# --- Fallback avec confirmation -------------------------------------------

@pytest.mark.asyncio
async def test_panne_emet_pending_confirmation_pas_de_bascule_silencieuse():
    tensorx = ProviderPanne("tensorx")
    ollama = ProviderMock("ollama")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ollama, "tensorx": tensorx, "mistral": ProviderMock("mistral")},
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
    assert ollama.appels == []
    # On confirme : la bascule vers le fournisseur suivant a lieu.
    # Requête sensible => suivant privé (ollama), jamais mistral.
    assert confirmation.payload["vers"] == "ollama"
    conf.resoudre(confirmation.id, True)
    events = await tache
    assert any(e["type"] == "pending_confirmation" and e["confirmation_type"] == "fallback_bascule" for e in events)
    assert ollama.appels, "après confirmation, le fournisseur suivant est appelé"
    assert events[-1]["fournisseur"] == "ollama"


@pytest.mark.asyncio
async def test_refus_de_confirmation_arrete_sans_bascule():
    ollama = ProviderMock("ollama")
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ollama, "tensorx": ProviderPanne("tensorx"), "mistral": ProviderMock("mistral")},
                PolitiqueFactice(Decision(sensible=True)), conf)

    async def refuser():
        while not conf._en_attente:
            await asyncio.sleep(0.01)
        ident = next(iter(conf._en_attente))
        conf.resoudre(ident, False)

    tache = asyncio.create_task(collecter(r, requete()))
    await refuser()
    events = await tache
    assert ollama.appels == [], "refus => jamais d'appel au fournisseur suivant"
    assert any(e["type"] == "error" and "fallback_refuse" in e["message"] for e in events)
    assert events[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_timeout_de_confirmation():
    ollama = ProviderMock("ollama")
    conf = GestionnaireConfirmations(1)
    r = Routeur(config_test(),
                {"ollama": ollama, "tensorx": ProviderPanne("tensorx"), "mistral": ProviderMock("mistral")},
                PolitiqueFactice(Decision(sensible=True)), conf)
    events = await collecter(r, requete())
    assert ollama.appels == []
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
    # Requête sensible : la chaîne essayée est [tensorx, ollama] (mistral
    # filtré par la politique). La dernière panne n'a plus de suivant.
    erreurs = [e["message"] for e in events if e["type"] == "error"]
    assert any("fournisseur_indisponible:ollama" in m for m in erreurs)
    assert len(erreurs) == 1  # un seul message d'erreur terminal
    confirmations = [e for e in events if e["type"] == "pending_confirmation"]
    assert len(confirmations) == 1  # tensorx->ollama ; ensuite plus de privé disponible


@pytest.mark.asyncio
async def test_panne_en_cours_de_streaming():
    """Panne après des tokens partiels : confirmation, puis `token_reset`
    avant les tokens du fournisseur de reprise (spec n°7)."""
    ollama = ProviderMock("ollama", ["[ollama] complet "])
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ollama,
                 "tensorx": ProviderPanneApresDebut("tensorx"),
                 "mistral": ProviderMock("mistral")},
                PolitiqueFactice(Decision(sensible=True)), conf)

    async def confirmer():
        while not conf._en_attente:
            await asyncio.sleep(0.01)
        conf.resoudre(next(iter(conf._en_attente)), True)

    tache = asyncio.create_task(collecter(r, requete()))
    await confirmer()
    events = await tache
    # Les tokens partiels du fournisseur tombé restent dans le flux...
    assert events[0] == {"type": "token", "text": "[tensorx] début "}
    assert events[1]["type"] == "pending_confirmation"
    # ...mais un événement token_reset est émis avant ceux du fournisseur
    # de reprise, pour que le client écarte le texte partiel.
    assert events[2] == {"type": "token_reset", "depuis": "tensorx", "vers": "ollama"}
    assert events[3] == {"type": "token", "text": "[ollama] complet "}
    assert events[-1] == {"type": "done", "fournisseur": "ollama"}
    # Aucun token_reset si le fournisseur tombé n'avait rien émis.
    # (couvert par test_panne_emet_pending_confirmation... : ProviderPanne
    # n'émet aucun token, la confirmation puis la reprise ne produisent
    # jamais de token_reset dans ces flux)


@pytest.mark.asyncio
async def test_pas_de_token_reset_sans_tokens_partiels():
    """Panne avant tout token : pas d'événement token_reset dans le flux."""
    ollama = ProviderMock("ollama", ["[ollama] complet "])
    conf = GestionnaireConfirmations(2)
    r = Routeur(config_test(),
                {"ollama": ollama, "tensorx": ProviderPanne("tensorx"),
                 "mistral": ProviderMock("mistral")},
                PolitiqueFactice(Decision(sensible=True)), conf)

    async def confirmer():
        while not conf._en_attente:
            await asyncio.sleep(0.01)
        conf.resoudre(next(iter(conf._en_attente)), True)

    tache = asyncio.create_task(collecter(r, requete()))
    await confirmer()
    events = await tache
    assert not any(e["type"] == "token_reset" for e in events)
    assert events[-1]["fournisseur"] == "ollama"
