"""Export « chat » Markdown : frontmatter YAML, rendu lisible, dossier
notes/chats/ (conforme aux notes C7)."""

import yaml

from memoire import Evenement
from memoire.chat import exporter, rendre_markdown, titre_de


def session_demo():
    return [
        Evenement(session_id="s1", device_id="telephone", role="user",
                  content="Bonjour, peux-tu résumer le projet ?"),
        Evenement(session_id="s1", device_id="telephone", role="assistant",
                  content="Le projet Pure-Améthyste est un\nassistant vocal privé."),
        Evenement(session_id="s1", device_id="bureau", role="system",
                  content="fournisseur_indisponible"),  # écarté du rendu
        Evenement(session_id="s1", device_id="bureau", role="user",
                  content="Merci !"),
        Evenement(session_id="s1", device_id="bureau", role="assistant",
                  content="Avec plaisir."),
    ]


def test_export_dans_notes_chats_avec_frontmatter(tmp_path):
    chemin = exporter(session_demo(), "s1", tmp_path / "notes")
    assert chemin.exists()
    assert chemin.parent == tmp_path / "notes" / "chats"
    texte = chemin.read_text(encoding="utf-8")
    # frontmatter YAML parseable, clés attendues
    assert texte.startswith("---\n")
    bloc = texte.split("---")[1]
    front = yaml.safe_load(bloc)
    assert front["session_id"] == "s1"
    assert front["messages"] == 4  # le système ne compte pas
    assert front["appareils"] == ["bureau", "telephone"]
    assert front["titre"].startswith("Bonjour, peux-tu résumer")
    assert "date" in front and "exporte_le" in front


def test_rendu_lisible_roles_et_citations(tmp_path):
    texte = rendre_markdown(session_demo(), "s1",
                            __import__("memoire").schema.maintenant())
    assert "# Bonjour, peux-tu résumer le projet ?" in texte
    assert "**Antoine**" in texte
    assert "**Pure-Améthyste**" in texte
    assert "> Le projet Pure-Améthyste est un" in texte
    assert "> assistant vocal privé." in texte
    # les événements système ne sont pas rendus
    assert "fournisseur_indisponible" not in texte
    # chaque message est daté (heure)
    assert "— " in texte


def test_titre_tronque_et_multiligne():
    evenements = [Evenement(session_id="s", role="user",
                           content="première ligne très très très longue " * 5 + "\n-suite")]
    titre = titre_de(evenements)
    assert "…" in titre and "\n" not in titre and "-suite" not in titre
    assert titre_de([Evenement(session_id="s", role="assistant", content="x")]) == "Session"


def test_reexport_meme_fichier(tmp_path):
    """Le nom est déterministe : un ré-export écrase le même fichier
    (les notes sont la source de vérité ; l'append-only, c'est pour les
    archives JSONL)."""
    chemin1 = exporter(session_demo(), "s1", tmp_path / "notes")
    chemin2 = exporter(session_demo(), "s1", tmp_path / "notes")
    assert chemin1 == chemin2
    assert chemin1.exists()


def test_unicode_et_accents(tmp_path):
    evenements = [
        Evenement(session_id="éà", device_id="tél", role="user", content="Ça marche ?"),
        Evenement(session_id="éà", device_id="tél", role="assistant", content="Oui, été û…"),
    ]
    chemin = exporter(evenements, "éà", tmp_path / "notes")
    texte = chemin.read_text(encoding="utf-8")
    assert "Ça marche ?" in texte and "Oui, été û…" in texte
