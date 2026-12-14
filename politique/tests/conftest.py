"""Aides aux tests de la politique : insertion du src + politique de base."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from politique import MoteurPolitique, charger_politique, compiler

# Politique de référence pour les tests : chaque test la dérive (copies
# modifiées) plutôt que de dépendre de la politique d'exemple du dépôt.
POLITIQUE_BASE = """
version: 1
fournisseurs: [ollama, tensorx, mistral]
destinations:
  local: T0
  externe: T2
  internet: T3
axes:
  donnee:
    regles:
      - motifs: ["mot de passe"]
        niveau: D3
      - motifs: ["santé"]
        niveau: D2
        doute: true
    defaut: D1
  action:
    regles:
      - motifs: ["achète", "acheter"]
        niveau: A3
      - motifs: ["écris", "envoie"]
        niveau: A2
      - motifs: ["résume"]
        niveau: A1
    defaut: A0
  destination:
    regles:
      - motifs: ["internet"]
        niveau: T3
    defaut: T0
actions:
  ttl_defaut_s: 120
  types:
    mail:
      redactionnel: true
      niveau_action: A2
      destination: internet
      ttl_s: 300
    note:
      redactionnel: true
      niveau_action: A1
      destination: local
    domotique:
      redactionnel: false
      niveau_action: A3
      destination: local
      ttl_s: 60
confirmation:
  table:
    - quand: {action_min: A3}
      niveau: C3
    - quand: {donnee_min: D2}
      niveau: C2
  defaut: C0
regles:
  - id: secrets-prive
    type: strict
    quand: {donnee_min: D3}
    garde: {type: prive_uniquement}
  - id: depenses-c3
    type: strict
    quand: {action_min: A3}
    garde: {type: exiger_confirmation, niveau: C3}
  - id: jamais-internet
    type: strict
    quand: {action_min: A1}
    garde: {type: bloquer_destination, destinations: [internet]}
  - id: force-tensorx
    type: strict
    quand: {donnee: D3}
    garde: {type: fournisseur_force, fournisseur: tensorx}
  - id: ton-sante
    type: jugement
    severite: haute
    quand: {donnee_min: D2}
    prompt: "Sujet santé : réponds avec prudence factuelle."
  - id: ton-neutre
    type: jugement
    severite: basse
    quand: {}
    prompt: "Ton neutre et concis."
"""


def ecrire_politique(tmp_path: Path, contenu: str, nom: str = "politique.yaml") -> Path:
    chemin = tmp_path / nom
    chemin.write_text(contenu, encoding="utf-8")
    return chemin


def moteur_depuis_yaml(tmp_path: Path, contenu: str = POLITIQUE_BASE) -> MoteurPolitique:
    politique = charger_politique(ecrire_politique(tmp_path, contenu))
    return MoteurPolitique(compiler(politique))


@pytest.fixture
def moteur(tmp_path) -> MoteurPolitique:
    return moteur_depuis_yaml(tmp_path)
