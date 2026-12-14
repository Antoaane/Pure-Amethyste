"""Archives JSONL : session simulée relisible, append-only, épinglage du
mois, flush par événement (crash simulé), intégrité."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from memoire import Archives, ErreurMemoire, Evenement
from memoire.schema import identifiant_session


def evenement(session_id="s1", role="user", content="bonjour", ts=None, **kw):
    donnees = {
        "session_id": session_id, "role": role, "content": content,
        "device_id": kw.get("device_id", "tel"), "meta": kw.get("meta", {"x": 1}),
    }
    if ts is not None:
        donnees["ts"] = ts
    return Evenement(**donnees)


def test_session_simulee_archive_relisible(tmp_path):
    """Une session simulée produit une archive complète et relisible :
    une ligne par événement, champs exacts de la spec."""
    archives = Archives(tmp_path / "history")
    for i in range(3):
        archives.ajouter(evenement(role="user" if i % 2 == 0 else "assistant",
                                   content=f"message {i}"))
    lus = archives.lire("s1")
    assert [e.content for e in lus] == ["message 0", "message 1", "message 2"]
    for e in lus:
        assert set(e.model_dump()) >= {
            "ts", "session_id", "device_id", "role", "content", "meta"
        }
        assert e.device_id == "tel" and e.meta == {"x": 1}


def test_chemin_yyyy_mm_par_premier_evenement(tmp_path):
    archives = Archives(tmp_path / "history")
    juin = datetime(2025, 6, 30, 23, 59, tzinfo=UTC)
    juillet = juin + timedelta(days=1)
    archives.ajouter(evenement(ts=juin))
    # événement en juillet : MÊME fichier, épinglé au mois de juin
    archives.ajouter(evenement(ts=juillet, role="assistant", content="suite"))
    fichiers = list((tmp_path / "history").rglob("*.jsonl"))
    assert len(fichiers) == 1
    assert fichiers[0].relative_to(tmp_path / "history").as_posix().startswith("2025/06/")
    assert len(archives.lire("s1")) == 2
    # un NOUVEAU processus retrouve bien le fichier épinglé
    assert Archives(tmp_path / "history").chemin_session("s1") == fichiers[0]


def test_session_inconnue_vide(tmp_path):
    archives = Archives(tmp_path / "history")
    assert archives.lire("jamais-vue") == []


def test_append_only_ne_reecrit_jamais(tmp_path):
    """Le fichier n'est ouvert qu'en mode ajout : les lignes passées ne
    changent jamais, quel que soit le nombre d'ajouts."""
    archives = Archives(tmp_path / "history")
    archives.ajouter(evenement(content="premier"))
    chemin = archives.chemin_session("s1")
    avant = chemin.read_bytes()
    archives.ajouter(evenement(role="assistant", content="deuxième"))
    apres = chemin.read_bytes()
    assert apres.startswith(avant)  # octets initiaux intacts
    assert apres.count(b"\n") == 2


def test_crash_simule_ne_perd_aucun_evenement_flush(tmp_path):
    """Flush après chaque événement : un « crash » (le processus disparaît
    sans ménagement — rien à fermer) ne perd AUCUN événement déjà flushé."""
    archives = Archives(tmp_path / "history")
    for i in range(5):
        archives.ajouter(evenement(content=f"événement {i}"))
    # crash : on abandonne l'objet tel quel et on relit le fichier à froid
    chemin = archives.chemin_session("s1")
    lignes = chemin.read_text(encoding="utf-8").strip().splitlines()
    assert len(lignes) == 5
    assert json.loads(lignes[-1])["content"] == "événement 4"


def test_ligne_partielle_finale_tolerée(tmp_path):
    """Crash PENDANT l'écriture : la ligne partielle finale est ignorée,
    les événements précédents sont intacts."""
    archives = Archives(tmp_path / "history")
    archives.ajouter(evenement(content="premier"))
    chemin = archives.chemin_session("s1")
    with open(chemin, "a", encoding="utf-8") as fichier:
        fichier.write('{"ts": "2025-06-01T10:00:00+00:00", "session_id": "s1"')  # pas de \n
    lus = archives.lire("s1")
    assert [e.content for e in lus] == ["premier"]


def test_ligne_corrompue_au_milieu_archive_abîmée(tmp_path):
    """Une ligne corrompée au MILIEU n'est pas un crash d'écriture : c'est
    une archive abîmée, signalée explicitement."""
    archives = Archives(tmp_path / "history")
    archives.ajouter(evenement(content="premier"))
    chemin = archives.chemin_session("s1")
    with open(chemin, "a", encoding="utf-8") as fichier:
        fichier.write('{"corrompu": vrai\n')  # ligne cassée mais complète
    archives.ajouter(evenement(role="assistant", content="troisième"))
    with pytest.raises(ErreurMemoire, match="archive corrompue"):
        archives.lire("s1")


def test_role_invalide_rejete(tmp_path):
    archives = Archives(tmp_path / "history")
    with pytest.raises(ValueError, match="role"):
        archives.ajouter(evenement(role="intrus"))


def test_identifiant_session_deterministe_et_sur():
    """Id sûr : repris tel quel ; id douteux : uuid5 déterministe (même
    session -> même fichier), sans caractère dangereux pour le FS."""
    assert identifiant_session("123e4567-e89b-12d3-a456-426614174000") == (
        "123e4567-e89b-12d3-a456-426614174000"
    )
    assert identifiant_session("session-42") == "session-42"
    bizarre = "../../etc/passwd ou n'importe quoi"
    a, b = identifiant_session(bizarre), identifiant_session(bizarre)
    assert a == b
    assert "/" not in a and "\\" not in a
    assert identifiant_session(bizarre) != identifiant_session(bizarre + "!")
