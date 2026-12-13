"""Actions en attente : champs de la spec, TTL par type, statuts,
multi-surfaces, expiration silencieuse (jamais exécutée)."""

import asyncio
from datetime import UTC, datetime, timedelta

from politique import MagasinActions


def test_champs_exact_de_la_spec():
    magasin = MagasinActions({"mail": 300}, 120)
    action = magasin.creer("mail", {"brouillon": "Bonjour"}, "C3", ["telephone", "tablette"])
    champs = set(action.model_dump())
    assert champs == {
        "id", "type", "payload", "niveau_confirmation", "surfaces_notifiees", "ttl",
        "expire_le", "cree_le",
    }
    assert action.ttl == 300
    assert action.niveau_confirmation == "C3"
    assert action.surfaces_notifiees == ["telephone", "tablette"]
    assert action.expire_le - action.cree_le == timedelta(seconds=300)


def test_ttl_par_type_et_defaut():
    magasin = MagasinActions({"mail": 300, "domotique": 60}, 42)
    assert magasin.creer("mail", {}, "C2").ttl == 300
    assert magasin.creer("domotique", {}, "C2").ttl == 60
    assert magasin.creer("type-inconnu", {}, "C2").ttl == 42


def test_confirmer_valide_pour_toutes_les_surfaces():
    """Une action confirmée depuis n'importe quelle surface est validée
    pour toutes : statut global, disparition partout (critère C2)."""
    magasin = MagasinActions(ttl_defaut=120)
    action = magasin.creer("mail", {}, "C3", ["telephone", "tablette"])
    assert len(magasin.lister()) == 1

    ok, statut, _ = magasin.confirmer(action.id, surface="telephone")
    assert ok and statut == "confirmee"

    # vue de la tablette (et de toute surface) : plus rien en attente
    assert magasin.lister() == []
    assert magasin.obtenir(action.id) is None

    # re-trancher depuis une autre surface : refusé (déjà tranchée)
    assert magasin.refuser(action.id, surface="tablette")[0] is False


def test_refuser():
    magasin = MagasinActions()
    action = magasin.creer("note", {}, "C2")
    ok, statut, _ = magasin.refuser(action.id)
    assert ok and statut == "refusee"
    assert magasin.lister() == []


def test_ttl_expiree_abandonnee_jamais_executee():
    """Expiration silencieuse : l'action est abandonnée, jamais exécutée ;
    l'API (magasin) la signale comme expirée à quiconque la sollicite."""
    magasin = MagasinActions({"bref": 0}, 120)  # TTL 0 : expire immédiatement
    action = magasin.creer("bref", {}, "C2")
    assert magasin.lister() == []  # disparue silencieusement

    ok, statut, raison = magasin.confirmer(action.id)
    assert not ok
    assert statut == "expiree"
    assert "expirée" in raison
    assert "jamais exécutée" in raison


def test_ttl_expiree_apres_duree():
    magasin = MagasinActions(ttl_defaut=120)
    action = magasin.creer("note", {}, "C2")
    # on avance l'horloge de l'action sans attendre réellement
    action.expire_le = datetime.now(UTC) - timedelta(seconds=1)
    assert magasin.lister() == []
    assert magasin.confirmer(action.id)[1] == "expiree"


def test_action_inconnue():
    magasin = MagasinActions()
    assert magasin.confirmer("inconnu") == (False, "inconnue", "action inconnue")
    assert magasin.refuser("inconnu")[0] is False


async def test_attendre_confirmee_prealable():
    magasin = MagasinActions()
    action = magasin.creer("mail", {}, "C3")
    magasin.confirmer(action.id)
    assert await magasin.attendre(action) is True


async def test_attendre_refusee_prealable():
    magasin = MagasinActions()
    action = magasin.creer("mail", {}, "C3")
    magasin.refuser(action.id)
    assert await magasin.attendre(action) is False


async def test_attendre_debloquee_par_une_autre_surface():
    """L'attente (orchestrateur) se débloque quand N'IMPORTE QUELLE
    surface tranche."""
    magasin = MagasinActions()
    action = magasin.creer("mail", {}, "C3")

    async def trancher_plus_tard():
        await asyncio.sleep(0.01)
        magasin.confirmer(action.id, surface="telephone")

    tache = asyncio.create_task(trancher_plus_tard())
    assert await magasin.attendre(action) is True
    await tache


async def test_attendre_expiree_renvoie_none():
    """Expirée : None — abandon, jamais exécutée."""
    magasin = MagasinActions({"bref": 0})
    action = magasin.creer("bref", {}, "C2")
    assert await magasin.attendre(action) is None
