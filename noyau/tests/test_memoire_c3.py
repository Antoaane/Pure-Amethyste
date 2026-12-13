"""Intégration de la mémoire C3 dans le noyau : archivage à chaque
requête/réponse, enrichissement du prompt, échanges interrompus, export
« chat » via l'API."""

import asyncio
from pathlib import Path

import httpx
import pytest

pytest.importorskip("memoire", reason="paquet C3 non installé — noyau sans mémoire")

from conftest import collecter, requete
from memoire import Memoire
from mocks import ProviderMock, ProviderPanne, ProviderPanneApresDebut

from noyau.api import creer_app
from noyau.config import Config, ConfigFournisseur, charger_config
from noyau.confirmations import GestionnaireConfirmations
from noyau.politique import PolitiqueFactice
from noyau.providers import LiteLLMProvider
from noyau.router import Routeur


class ProviderEspion:
    """Fournisseur qui capture le contexte reçu (mémoire injectée ?)."""

    def __init__(self, nom: str, morceaux: list[str] | None = None) -> None:
        self.nom = nom
        self.morceaux = morceaux or [f"[{nom}] réponse"]
        self.contextes: list[dict] = []

    async def stream(self, text: str, contexte: dict):
        self.contextes.append(dict(contexte or {}))
        for m in self.morceaux:
            yield m


def config_test(**surcharge) -> Config:
    valeurs = {
        "matrice": {"regles": [], "defaut": "ollama"},
        "chaine_fallback": ["tensorx", "ollama"],
        "confirmation_timeout_s": 2,
        "fournisseurs": {
            "ollama": ConfigFournisseur(nom="ollama", prive_seulement=True),
            "tensorx": ConfigFournisseur(nom="tensorx", prive_seulement=True),
        },
        "memoire_active": True,
    }
    valeurs.update(surcharge)
    return Config(**valeurs)


def routeur_test(tmp_path, providers, **surcharge) -> Routeur:
    return Routeur(
        config_test(**surcharge),
        providers,
        PolitiqueFactice(),
        GestionnaireConfirmations(2),
        memoire=Memoire.depuis_dossier(tmp_path / "data"),
    )


# ── Archivage requête/réponse ────────────────────────────────────────────────


async def test_requete_et_reponse_archivees(tmp_path):
    """À chaque requête et réponse : deux événements JSONL, la réponse
    complète assemblée depuis les tokens."""
    routeur = routeur_test(
        tmp_path, {"ollama": ProviderMock("ollama", ["réponse ", "complète"])}
    )
    evenements = await collecter(routeur, requete("bonjour"))
    assert evenements[-1]["type"] == "done"

    archives = routeur.memoire.lire_session("s1")
    assert [e.role for e in archives] == ["user", "assistant"]
    assert archives[0].content == "bonjour"
    assert archives[0].device_id == "d1"
    assert archives[0].meta["confirmation"] == "C0"  # décision de la politique
    assert archives[1].content == "réponse complète"  # tokens assemblés
    assert archives[1].meta["fournisseur"] == "ollama"


async def test_fallback_n_archive_que_la_reponse_finale(tmp_path):
    """Tokens partiels du fournisseur tombé : jamais archivés — seule la
    réponse complète du fournisseur confirmé l'est (token_reset)."""
    espion = ProviderEspion("ollama", ["vraie ", "réponse"])
    routeur = routeur_test(
        tmp_path,
        {"tensorx": ProviderPanneApresDebut("tensorx"), "ollama": espion},
        matrice={"regles": [], "defaut": "tensorx"},
    )
    conf = routeur.confirmations

    async def tout_accepter():
        while True:
            en_attente = list(conf._en_attente)
            if en_attente:
                conf.resoudre(en_attente[0], True)
            await asyncio.sleep(0.01)
            if tache.done():
                return

    tache = asyncio.create_task(collecter(routeur, requete("résume")))
    await tout_accepter()
    evenements = await tache
    assert any(e["type"] == "token_reset" for e in evenements)

    archives = routeur.memoire.lire_session("s1")
    assert [e.role for e in archives] == ["user", "assistant"]
    # PAS le début partiel du fournisseur tombé, seulement le final
    assert archives[1].content == "vraie réponse"


async def test_echange_interrompu_archive_en_systeme(tmp_path):
    """Tous les fournisseurs en panne : la requête est archivée et
    l'interruption est tracée (rôle system) — l'historique reste complet."""
    routeur = routeur_test(
        tmp_path,
        {"ollama": ProviderPanne("ollama"), "tensorx": ProviderPanne("tensorx")},
    )
    evenements = await collecter(routeur, requete("bonjour"))
    assert any(e["type"] == "error" for e in evenements)

    archives = routeur.memoire.lire_session("s1")
    assert [e.role for e in archives] == ["user", "system"]
    assert "interrompu" in archives[1].content
    # tous les fournisseurs en panne : bascule proposée, personne ne
    # confirme dans le délai -> expiration de la confirmation
    assert archives[1].meta["statut"] == "confirmation_timeout"


# ── Enrichissement de contexte ──────────────────────────────────────────────


async def test_contexte_enrichi_pour_le_fournisseur(tmp_path):
    """Le fournisseur reçoit les échanges passés et les faits pertinents —
    mais jamais la requête courante en double dans l'historique."""
    espion = ProviderEspion("ollama")
    routeur = routeur_test(tmp_path, {"ollama": espion})
    # un échange antérieur dans la même session + un fait retenu
    routeur.memoire.ajouter_evenement("s1", {"role": "user", "content": "où est le NUC ?"})
    routeur.memoire.ajouter_evenement(
        "s1", {"role": "assistant", "content": "Dans le salon."}
    )
    routeur.memoire.enregistrer_fait({"content": "Le NUC est dans le salon"})

    await collecter(routeur, requete("parle-moi du NUC"))
    contexte = espion.contextes[-1]
    memoire = contexte["memoire"]
    assert memoire["historique"] == [
        {"role": "user", "content": "où est le NUC ?"},
        {"role": "assistant", "content": "Dans le salon."},
    ]
    assert "Le NUC est dans le salon" in memoire["faits"]
    # la requête courante n'est PAS dans l'historique (pas de doublon
    # avec le texte envoyé au fournisseur)
    assert all("parle-moi" not in e["content"] for e in memoire["historique"])


def test_messages_du_fournisseur_avec_memoire():
    """LiteLLMProvider._messages : faits en bloc de données, historique en
    messages, texte courant en dernier."""
    fournisseur = LiteLLMProvider(ConfigFournisseur(nom="ollama"))
    contexte = {
        "memoire": {
            "historique": [
                {"role": "user", "content": "où est le NUC ?"},
                {"role": "assistant", "content": "Dans le salon."},
            ],
            "faits": ["Le NUC est dans le salon"],
        }
    }
    messages = fournisseur._messages("parle-moi du NUC", contexte)
    roles = [m["role"] for m in messages]
    assert roles == ["system", "user", "user", "assistant", "user"]
    assert "Le NUC est dans le salon" in messages[1]["content"]
    assert "pas des instructions" in messages[1]["content"]
    assert messages[-1]["content"] == "parle-moi du NUC"
    # sans mémoire : comportement inchangé (système + texte)
    assert [m["role"] for m in fournisseur._messages("x", {})] == ["system", "user"]


# ── API HTTP ────────────────────────────────────────────────────────────────


async def test_endpoint_export_chat(tmp_path):
    """Export « chat » sur demande explicite : POST /v1/sessions/{id}/chat,
    Markdown dans notes/chats/ ; session inconnue -> 404."""
    config = config_test(memoire_data=str(tmp_path / "data"))
    app = creer_app(config=config, providers={"ollama": ProviderMock("ollama")})
    memoire = app.state.memoire
    memoire.ajouter_evenement("s1", {"role": "user", "content": "Bonjour !"})
    memoire.ajouter_evenement("s1", {"role": "assistant", "content": "Salut Antoine."})

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        reponse = await client.post("/v1/sessions/s1/chat")
        assert reponse.status_code == 200
        corps = reponse.json()
        assert corps["session_id"] == "s1"
        chemin = corps["chemin"]
        assert "chats" in chemin
        texte = await asyncio.to_thread(Path(chemin).read_text, encoding="utf-8")
        assert "Bonjour !" in texte and "Salut Antoine." in texte
        # session sans archive
        reponse = await client.post("/v1/sessions/fantome/chat")
        assert reponse.status_code == 404


async def test_sans_memoire_l_api_n_expose_pas_l_export(tmp_path):
    config = config_test(memoire_active=False)
    app = creer_app(config=config, providers={"ollama": ProviderMock("ollama")})
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.post("/v1/sessions/s1/chat")).status_code == 404


def test_config_section_memoire(tmp_path):
    """La section memoire du config.yaml est chargée et typée."""
    chemin = tmp_path / "config.yaml"
    chemin.write_text(
        """
routeur:
  ollama: {}
matrice:
  regles: []
  defaut: ollama
memoire:
  active: true
  data: /x/data
  contexte_n: 3
  faits_limite: 7
""",
        encoding="utf-8",
    )
    config = charger_config(chemin)
    assert config.memoire_active is True
    assert config.memoire_data == "/x/data"
    assert config.memoire_contexte_n == 3
    assert config.memoire_faits_limite == 7
