"""Base de faits SQLite : schéma, idempotence sur le contenu, recherche
par mots-clés (accents, casse, échappement LIKE, score)."""

from memoire import BaseFaits, Fait, mots_cles


def test_enregistrer_puis_relire_schema(tmp_path):
    base = BaseFaits(tmp_path / "context.db")
    fait, cree = base.enregistrer(Fait(content="Antoine habite à Lyon",
                                       kind="fait", source_session="s1"))
    assert cree
    assert fait.id is not None
    assert fait.created_at is not None and fait.updated_at is not None
    assert fait.confidence == 1.0
    tous = base.tous()
    assert [f.content for f in tous] == ["Antoine habite à Lyon"]


def test_meme_fait_deux_fois_pas_de_doublon(tmp_path):
    """Enregistrer le même contenu deux fois ne crée pas de doublon :
    une seule ligne, mise à jour (updated_at, source, confidence max)."""
    base = BaseFaits(tmp_path / "context.db")
    premier, cree = base.enregistrer(
        Fait(content="Antoine préfère le café sans sucre", source_session="s1")
    )
    assert cree
    deuxieme, cree = base.enregistrer(
        Fait(content="Antoine préfère le café sans sucre",
             source_session="s2", confidence=0.5)
    )
    assert not cree
    assert deuxieme.id == premier.id
    assert deuxieme.source_session == "s2"  # mis à jour
    assert deuxieme.confidence == 1.0  # max(1.0, 0.5)
    assert deuxieme.created_at == premier.created_at  # création intacte
    assert len(base.tous()) == 1


def test_faits_pertinents_par_mots_cles(tmp_path):
    """faits_pertinents retrouve un fait par mots-clés, insensible à la
    casse et aux accents ; limite respectée."""
    base = BaseFaits(tmp_path / "context.db")
    base.enregistrer(Fait(content="Antoine préfère le thé vert l'après-midi"))
    base.enregistrer(Fait(content="Le serveur du salon s'appelle NUC"))
    trouves = base.pertinents("quel thé boit Antoine ?", limite=5)
    assert [f.content for f in trouves] == ["Antoine préfère le thé vert l'après-midi"]
    trouves = base.pertinents("THE apres-midi", limite=5)  # sans accents
    assert len(trouves) == 1
    assert base.pertinents("complètement hors sujet xyzzy", limite=5) == []
    # pas de mots-clés exploitables -> rien
    assert base.pertinents("le la les de", limite=5) == []


def test_faits_pertinents_score_et_limite(tmp_path):
    """Plus de mots partagés = mieux classé ; limite appliquée."""
    base = BaseFaits(tmp_path / "context.db")
    base.enregistrer(Fait(content="Antoine travaille sur Pure-Améthyste"))
    base.enregistrer(Fait(content="Pure-Améthyste tourne sur le NUC du salon"))
    trouves = base.pertinents("Pure-Améthyste NUC salon", limite=1)
    assert len(trouves) == 1
    assert trouves[0].content == "Pure-Améthyste tourne sur le NUC du salon"


def test_like_echappe_les_jokers(tmp_path):
    """% et _ dans un fait ne cassent pas la recherche."""
    base = BaseFaits(tmp_path / "context.db")
    base.enregistrer(Fait(content="mot de passe au format ab%cd_ef"))
    assert base.pertinents("format ab%cd_ef", limite=5)
    assert base.pertinents("abcdaef", limite=5) == []  # _ n'est pas un joker


def test_mots_cles_filtrage():
    assert mots_cles("Quel est LE mot de passe de la base ?") == ["mot", "passe", "base"]
    assert mots_cles("") == []
    assert len(mots_cles(" ".join(f"mot{i}" for i in range(30)))) == 10
