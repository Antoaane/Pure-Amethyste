"""Extraction déterministe de faits : formulations explicites, contenu
après le motif, kind (dont l'override préférence), cas limites."""

from memoire import extraire_fait

FORMULATIONS = [
    {"motif": "retiens que", "kind": "fait"},
    {"motif": "souviens-toi que", "kind": "fait"},
    {"motif": "note que", "kind": "fait"},
    {"motif": "je préfère", "kind": "preference"},
    {"motif": "j'aime", "kind": "preference"},
]


def test_retiens_que_extrait_le_contenu_apres_le_motif():
    extraction = extraire_fait("Retiens que j'habite à Lyon.", FORMULATIONS)
    assert extraction == {"content": "j'habite à Lyon", "kind": "fait"}


def test_insensible_a_la_casse():
    assert extraire_fait("RETIENS QUE j'habite à Lyon", FORMULATIONS) == {
        "content": "j'habite à Lyon", "kind": "fait",
    }


def test_premiere_formulation_qui_matche_gagne():
    """« retiens que » précède « note que » : le fait commence après le
    PREMIER motif, pas après les suivants."""
    extraction = extraire_fait("Retiens que note que je suis là", FORMULATIONS)
    assert extraction["content"] == "note que je suis là"


def test_souviens_toi_et_note_que():
    assert extraire_fait("Souviens-toi que le NUC est dans le salon", FORMULATIONS) == {
        "content": "le NUC est dans le salon", "kind": "fait",
    }
    assert extraire_fait("Note que je serai absent", FORMULATIONS) == {
        "content": "je serai absent", "kind": "fait",
    }


def test_je_prefere_et_j_aime_sont_des_preferences():
    assert extraire_fait("Je préfère le café sans sucre", FORMULATIONS) == {
        "content": "le café sans sucre", "kind": "preference",
    }
    assert extraire_fait("j'aime le thé vert", FORMULATIONS) == {
        "content": "le thé vert", "kind": "preference",
    }


def test_override_preference_dans_le_contenu():
    """« retiens que je préfère… » : kind forcé en préférence même via une
    formulation « fait » (spec : préférence si je préfère/j'aime)."""
    extraction = extraire_fait("Retiens que je préfère les réponses concises", FORMULATIONS)
    assert extraction == {"content": "je préfère les réponses concises",
                           "kind": "preference"}
    # variante sans accents (STT) reconnue comme préférence aussi
    assert extraire_fait("Retiens que je prefere le café", FORMULATIONS)["kind"] == "preference"


def test_sans_formulation_aucun_fait():
    assert extraire_fait("bonjour, quelle météo demain ?", FORMULATIONS) is None
    assert extraire_fait("", FORMULATIONS) is None


def test_motif_sans_contenu_exploitable():
    assert extraire_fait("retiens que", FORMULATIONS) is None
    assert extraire_fait("retiens que ...", FORMULATIONS) is None
    assert extraire_fait("souviens-toi que ?", FORMULATIONS) is None


def test_ponctuation_de_fin_retiree():
    extraction = extraire_fait("retiens que j'habite à Lyon !?;.", FORMULATIONS)
    assert extraction["content"] == "j'habite à Lyon"


def test_contenu_plafonne():
    long_texte = "x" * 600
    extraction = extraire_fait(f"retiens que {long_texte}", FORMULATIONS)
    assert len(extraction["content"]) == 500


def test_formulations_customes_et_kind_defaut():
    """La liste vient de la config : d'autres formulations fonctionnent,
    et un kind absent retombe sur « fait »."""
    assert extraire_fait("grave dans le marbre que j'aime le silence",
                         [{"motif": "grave dans le marbre que"}]) == {
        "content": "j'aime le silence", "kind": "preference",
    }
    assert extraire_fait("mémorise ceci", [{"motif": "mémorise", "kind": "decision"}]) == {
        "content": "ceci", "kind": "decision",
    }
    # liste vide : déclencheur désactivé
    assert extraire_fait("retiens que x", []) is None
