"""Déclencheur d'enregistrement des faits (C3.bis) : formulation
détectée -> fait idempotent, pas de formulation -> rien, panne SQLite ->
requête servie, requête sensible -> fait enregistré mais log minimal."""

import logging
import sqlite3
import sys
from pathlib import Path

import pytest

pytest.importorskip("memoire", reason="paquet C3 non installé — noyau sans mémoire")

from conftest import collecter, requete
from memoire import Memoire

from noyau.config import Config, ConfigError, ConfigFournisseur, charger_config
from noyau.confirmations import GestionnaireConfirmations
from noyau.politique import PolitiqueFactice
from noyau.router import Routeur

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_memoire_c3 import ProviderEspion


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


def lignes_fait_enregistre(caplog) -> list[str]:
    return [r.message for r in caplog.records if '"fait_enregistre"' in r.message]


# ── Critères d'acceptation ──────────────────────────────────────────────────


async def test_retiens_que_enregistre_un_fait_retrouve_ensuite(tmp_path):
    """« Retiens que j'habite à Lyon » -> un fait en base, retrouvé par
    faits_pertinents à la requête suivante."""
    espion = ProviderEspion("ollama")
    routeur = routeur_test(tmp_path, {"ollama": espion})

    await collecter(routeur, requete("Retiens que j'habite à Lyon"))
    faits = routeur.memoire.faits.tous()
    assert len(faits) == 1
    assert faits[0].content == "j'habite à Lyon"
    assert faits[0].kind == "fait"
    assert faits[0].source_session == "s1"

    # requête suivante : le fait remonte dans le contexte du fournisseur
    await collecter(routeur, requete("où est-ce que j'habite déjà ?"))
    assert any("Lyon" in f for f in espion.contextes[-1]["memoire"]["faits"])


async def test_repetition_pas_de_doublon(tmp_path):
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})
    await collecter(routeur, requete("Retiens que j'habite à Lyon"))
    await collecter(routeur, requete("Retiens que j'habite à Lyon"))
    assert len(routeur.memoire.faits.tous()) == 1


async def test_sans_formulation_base_inchangee(tmp_path):
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})
    await collecter(routeur, requete("bonjour, quelle météo demain ?"))
    await collecter(routeur, requete("résume ce document"))
    assert routeur.memoire.faits.tous() == []


async def test_panne_sqlite_requete_malgre_tout_servie(tmp_path, monkeypatch, caplog):
    """Panne SQLite simulée : l'enregistrement échoue (journalisé) mais la
    requête est quand même routée et répondue."""
    caplog.set_level(logging.INFO, logger="noyau")
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})

    def panne(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(routeur.memoire, "enregistrer_fait", panne)
    evenements = await collecter(routeur, requete("Retiens que j'habite à Lyon"))

    assert any(e["type"] == "token" for e in evenements)
    assert evenements[-1]["type"] == "done"
    assert any('"memoire_erreur"' in r.message for r in caplog.records)
    # pas de fait_enregistre : l'écriture a échoué, jamais de faux succès
    assert lignes_fait_enregistre(caplog) == []


# ── Journal et kinds ────────────────────────────────────────────────────────


async def test_fait_sensible_enregistre_mais_log_minimal(tmp_path, caplog):
    """Requête sensible : le fait est enregistré, mais JAMAIS son contenu
    brut en log — seulement sa longueur et son kind."""
    caplog.set_level(logging.INFO, logger="noyau")
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})

    # « mot de passe » -> sensible pour la politique factice
    evenements = await collecter(
        routeur, requete("Retiens que mon mot de passe est hunter2")
    )
    assert evenements[-1]["type"] == "done"

    faits = routeur.memoire.faits.tous()
    assert len(faits) == 1  # enregistré quand même, localement
    assert faits[0].content == "mon mot de passe est hunter2"

    lignes = lignes_fait_enregistre(caplog)
    assert len(lignes) == 1
    assert "hunter2" not in lignes[0]
    assert "caracteres" in lignes[0]
    assert "contenu" not in lignes[0]


async def test_fait_non_sensible_log_complet(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="noyau")
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})
    await collecter(routeur, requete("Retiens que j'habite à Lyon"))
    lignes = lignes_fait_enregistre(caplog)
    assert len(lignes) == 1
    assert "j'habite à Lyon" in lignes[0]
    assert '"contenu"' in lignes[0]


async def test_je_prefere_enregistre_une_preference(tmp_path):
    routeur = routeur_test(tmp_path, {"ollama": ProviderEspion("ollama")})
    await collecter(routeur, requete("Je préfère le café sans sucre"))
    fait = routeur.memoire.faits.tous()[0]
    assert fait.kind == "preference"
    assert fait.content == "le café sans sucre"


async def test_formulations_vides_desactivent_le_declencheur(tmp_path):
    routeur = routeur_test(
        tmp_path, {"ollama": ProviderEspion("ollama")}, memoire_formulations=[]
    )
    await collecter(routeur, requete("Retiens que j'habite à Lyon"))
    assert routeur.memoire.faits.tous() == []


async def test_formulations_customes_depuis_la_config(tmp_path):
    custom = [{"motif": "grave dans le marbre que", "kind": "decision"}]
    routeur = routeur_test(
        tmp_path, {"ollama": ProviderEspion("ollama")}, memoire_formulations=custom
    )
    await collecter(routeur, requete("Grave dans le marbre que le projet démarre"))
    fait = routeur.memoire.faits.tous()[0]
    assert fait.kind == "decision"
    assert fait.content == "le projet démarre"


# ── Config ──────────────────────────────────────────────────────────────────


def ecrire_config(tmp_path, section_memoire: str):
    chemin = tmp_path / "config.yaml"
    chemin.write_text(
        f"""
routeur:
  ollama: {{}}
matrice:
  regles: []
  defaut: ollama
memoire:
{section_memoire}
""",
        encoding="utf-8",
    )
    return chemin


def test_config_formulations_par_defaut_si_absentes(tmp_path):
    config = charger_config(ecrire_config(tmp_path, "  active: true"))
    motifs = [e["motif"] for e in config.memoire_formulations]
    assert "retiens que" in motifs
    assert all(e["kind"] in ("preference", "fait", "decision") for e in config.memoire_formulations)


def test_config_formulations_customes_chargees(tmp_path):
    config = charger_config(
        ecrire_config(
            tmp_path,
            """  active: true
  formulation:
    - {motif: "n'oublie pas que", kind: fait}""",
        )
    )
    assert config.memoire_formulations == [{"motif": "n'oublie pas que", "kind": "fait"}]


@pytest.mark.parametrize(
    "section, attendu",
    [
        ("  formulation: {pas: une liste}", "une liste est attendue"),
        (
            """  formulation:
    - {motif: "x", kind: humeur}""",
            "kind invalide",
        ),
        (
            """  formulation:
    - {kind: fait}""",
            "clés requises",
        ),
        (
            """  formulation:
    - {motif: "  ", kind: fait}""",
            "motif vide",
        ),
    ],
)
def test_config_formulations_invalides_refusees(tmp_path, section, attendu):
    with pytest.raises(ConfigError, match=attendu):
        charger_config(ecrire_config(tmp_path, section))
