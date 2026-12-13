"""Validateur : politique d'exemple du dépôt, YAML invalide = échec
explicite, fusion multi-fichiers, contrôles croisés."""

import pytest
from conftest import POLITIQUE_BASE, ecrire_politique

from politique import ErreurPolitique, charger_politique, chemin_regles_defaut


def test_politique_exemple_du_depot_est_valide():
    """La politique livrée dans politique/regles doit toujours charger."""
    politique = charger_politique(chemin_regles_defaut())
    assert len(politique.regles) >= 2
    assert set(politique.axes) == {"donnee", "action", "destination"}


def test_fichier_unique_valide(tmp_path):
    politique = charger_politique(ecrire_politique(tmp_path, POLITIQUE_BASE))
    assert politique.fournisseurs == ["ollama", "tensorx", "mistral"]
    assert politique.confirmation.defaut == "C0"
    assert [r.id for r in politique.regles] == [
        "secrets-prive",
        "depenses-c3",
        "jamais-internet",
        "force-tensorx",
        "ton-sante",
        "ton-neutre",
    ]


def test_fusion_multi_fichiers(tmp_path):
    ecrire_politique(
        tmp_path, "version: 1\naxes:\n  donnee:\n    regles: []\n    defaut: D1\n", "10-axes.yaml"
    )
    ecrire_politique(
        tmp_path,
        """version: 1
axes:
  action:
    regles: []
    defaut: A0
  destination:
    regles: []
    defaut: T0
regles:
  - id: une-garde
    type: strict
    garde: {type: prive_uniquement}
""",
        "20-regles.yaml",
    )
    politique = charger_politique(tmp_path)
    assert [r.id for r in politique.regles] == ["une-garde"]
    assert set(politique.axes) == {"donnee", "action", "destination"}


@pytest.mark.parametrize(
    "ancien, nouveau, attendu",
    [
        # niveau bien formé mais d'un autre axe : contrôle croisé
        ("niveau: D3\n      - motifs", "niveau: A2\n      - motifs", "n'appartient pas à l'axe"),
        # regex invalide
        ('["mot de passe"]', '["[unclosed"]', "motif regex invalide"),
        # champ inconnu au document : jamais interprété en silence
        ("version: 1\n", "version: 1\ntoto: 1\n", "toto"),
        # version non supportée
        ("version: 1\n", "version: 2\n", "version"),
        # défaut d'axe d'un autre axe
        ("defaut: D1\n", "defaut: A1\n", "n'est pas un niveau de l'axe"),
        # règle strict SANS garde : invalide, jamais dégradée en prompt
        ("- id: secrets-prive", "- id: sans-garde\n    type: strict\n    quand: {}\n  - id: secrets-prive",
         "garde"),
        # type de garde inconnu
        ("garde: {type: prive_uniquement}", "garde: {type: garde_inconnue}", "garde_inconnue"),
        # règle jugement sans prompt
        ("- id: ton-sante", "- id: sans-prompt\n    type: jugement\n    quand: {}\n  - id: ton-sante",
         "prompt"),
        # sévérité inconnue
        ("severite: haute", "severite: catastrophique", "severite"),
        # destination non déclarée pour un type d'action
        ("destination: internet", "destination: lune", "destination"),
        # fournisseur non déclaré dans une garde fournisseur_force
        ("fournisseur: tensorx}", "fournisseur: openai}", "non déclaré"),
        # liste blanche avec fournisseur non déclaré
        ("garde: {type: prive_uniquement}",
         "garde: {type: autoriser_fournisseurs, fournisseurs: [ollama, openai]}",
         "non déclarés"),
        # destination bloquée inconnue (garde)
        ("destinations: [internet]}", "destinations: [lune]}", "inconnue"),
        # niveau de confirmation invalide dans la table
        ("quand: {action_min: A3}\n      niveau: C3", "quand: {action_min: A3}\n      niveau: C9",
         "niveau"),
        # exiger_confirmation C0 : n'a pas de sens
        ("exiger_confirmation, niveau: C3}", "exiger_confirmation, niveau: C0}",
         "exiger_confirmation"),
        # id de règle mal formé
        ("- id: ton-sante", "- id: Ton Santé", "id"),
        # règle strict portant du texte de prompt : rejetée — une règle
        # strict ne peut JAMAIS embarquer de texte injectable
        ("garde: {type: prive_uniquement}",
         "garde: {type: prive_uniquement}\n    prompt: texte interdit", "prompt"),
    ],
)
def test_yaml_invalide_refuse_avec_message_explicite(tmp_path, ancien, nouveau, attendu):
    assert ancien in POLITIQUE_BASE, f"ancre absente de la politique de base : {ancien!r}"
    contenu = POLITIQUE_BASE.replace(ancien, nouveau, 1)
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(ecrire_politique(tmp_path, contenu))
    assert attendu in str(excinfo.value)


def test_ids_dupliques_refuses(tmp_path):
    contenu = POLITIQUE_BASE + """  - id: secrets-prive
    type: strict
    garde: {type: prive_uniquement}
"""
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(ecrire_politique(tmp_path, contenu))
    assert "déjà définie" in str(excinfo.value)


def test_defauts_contradatoires_entre_fichiers(tmp_path):
    ecrire_politique(tmp_path, "version: 1\naxes:\n  donnee:\n    regles: []\n    defaut: D1\n", "a.yaml")
    ecrire_politique(tmp_path, "version: 1\naxes:\n  donnee:\n    regles: []\n    defaut: D2\n", "b.yaml")
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(tmp_path)
    assert "contredit une définition précédente" in str(excinfo.value)


def test_axes_manquants(tmp_path):
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(ecrire_politique(tmp_path, "version: 1\n"))
    message = str(excinfo.value)
    assert "axes.donnee" in message
    assert "axes.action" in message
    assert "axes.destination" in message


def test_erreurs_agregees(tmp_path):
    """Tous les problèmes d'un fichier sont signalés en une fois."""
    contenu = """version: 1
axes:
  donnee:
    regles:
      - motifs: ["["]
        niveau: A2
    defaut: A1
  action:
    regles: []
    defaut: A0
  destination:
    regles: []
    defaut: T0
"""
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(ecrire_politique(tmp_path, contenu))
    message = str(excinfo.value)
    assert "motif regex invalide" in message
    assert "n'appartient pas à l'axe" in message
    assert "n'est pas un niveau de l'axe" in message


def test_dossier_vide_ou_chemin_inconnu(tmp_path):
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(tmp_path)  # dossier sans YAML
    assert "aucun fichier YAML" in str(excinfo.value)
    with pytest.raises(ErreurPolitique) as excinfo:
        charger_politique(tmp_path / "inexistant.yaml")
    assert "introuvable" in str(excinfo.value)
