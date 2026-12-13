"""Façade Memoire : l'API complète du noyau, bout en bout — session
simulée, contexte récent, faits idempotents, export chat, chemins."""

from datetime import UTC, datetime

from memoire import Evenement, Fait, Memoire, SessionInconnue


def test_session_simulee_bout_en_bout(tmp_path):
    """Une session simulée traverse toute l'API : événements archivés,
    contexte récent pour le prompt, export chat lisible."""
    memoire = Memoire.depuis_dossier(tmp_path / "data")
    for role, content in [
        ("user", "Bonjour, je m'appelle Antoine"),
        ("assistant", "Bonjour Antoine !"),
        ("user", "Quel temps fait-il à Lyon ?"),
        ("assistant", "Il pleut sur Lyon."),
    ]:
        memoire.ajouter_evenement("s1", {"role": role, "content": content,
                                         "device_id": "telephone"})

    # l'archive est complète et relisible
    lus = memoire.lire_session("s1")
    assert [e.role for e in lus] == ["user", "assistant", "user", "assistant"]

    # contexte_recent : les n derniers échanges, ordre chronologique
    derniers = memoire.contexte_recent("s1", 2)
    assert derniers == [
        {"role": "user", "content": "Quel temps fait-il à Lyon ?"},
        {"role": "assistant", "content": "Il pleut sur Lyon."},
    ]

    # export chat, conforme aux notes C7
    chemin = memoire.sauvegarder_chat("s1")
    assert chemin.exists()
    assert chemin.parent == tmp_path / "data" / "notes" / "chats"


def test_ajouter_evenement_modele_ou_dict(tmp_path):
    memoire = Memoire.depuis_dossier(tmp_path)
    memoire.ajouter_evenement("s1", {"role": "user", "content": "en dict"})
    memoire.ajouter_evenement(
        "s1", Evenement(session_id="autre", role="assistant", content="en modèle")
    )
    lus = memoire.lire_session("s1")
    assert [e.content for e in lus] == ["en dict", "en modèle"]
    assert all(e.session_id == "s1" for e in lus)  # session imposée


def test_faits_idempotents_et_pertinents(tmp_path):
    memoire = Memoire.depuis_dossier(tmp_path)
    _fait, cree = memoire.enregistrer_fait(
        Fait(content="Antoine préfère les réponses concises", kind="preference")
    )
    _, cree2 = memoire.enregistrer_fait(
        {"content": "Antoine préfère les réponses concises", "confidence": 0.9}
    )
    assert cree and not cree2
    trouves = memoire.faits_pertinents("réponse concise préférence", limite=3)
    assert [f.content for f in trouves] == ["Antoine préfère les réponses concises"]


def test_export_session_inconnue_refuse(tmp_path):
    memoire = Memoire.depuis_dossier(tmp_path)
    try:
        memoire.sauvegarder_chat("fantôme")
        raise AssertionError("SessionInconnue attendue")
    except SessionInconnue as exc:
        assert "fantôme" in str(exc)


def test_dossier_defaut_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PA_MEMOIRE_DATA", str(tmp_path / "env-data"))
    memoire = Memoire.depuis_dossier()
    memoire.ajouter_evenement("s1", {"role": "user", "content": "x"})
    assert (tmp_path / "env-data" / "history").exists()
    # argument explicite prioritaire sur l'environnement
    memoire2 = Memoire.depuis_dossier(tmp_path / "autre")
    memoire2.ajouter_evenement("s1", {"role": "user", "content": "x"})
    assert (tmp_path / "autre" / "history").exists()


def test_le_mois_est_epingle_a_travers_requetes(tmp_path):
    """Deux requêtes successives (nouveau contexte d'appel) retombent sur
    le même fichier : la session n'est jamais fragmentée."""
    ts = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)
    premiere = Memoire.depuis_dossier(tmp_path)
    premiere.ajouter_evenement("s1", {"role": "user", "content": "veille de fête",
                                      "ts": ts.isoformat()})
    nouvelle = Memoire.depuis_dossier(tmp_path)  # « redémarrage »
    nouvelle.ajouter_evenement("s1", {"role": "assistant", "content": "bonne année",
                                      "ts": "2026-01-01T00:01:00+00:00"})
    fichiers = list((tmp_path / "history").rglob("*.jsonl"))
    assert len(fichiers) == 1
    assert "2025/12" in fichiers[0].relative_to(tmp_path / "history").as_posix()
    assert len(nouvelle.lire_session("s1")) == 2
