"""Spec C1.bis n°5 : charger_config échoue au démarrage (message explicite)
si la matrice ou la chaîne de fallback référence un fournisseur inconnu, ou
si un niveau d'axe est invalide."""

from pathlib import Path

import pytest

from noyau.config import ConfigError, charger_config

CHEMIN_CONFIG_LIVRÉE = Path(__file__).resolve().parents[1] / "config" / "config.yaml"

CONFIG_VALIDE = """
routeur:
  ollama: {}
  tensorx: {}
  mistral: {}
matrice:
  regles:
    - nom: r
      quand: {}
      fournisseur: ollama
  defaut: ollama
fallback:
  chaine: [tensorx, mistral, ollama]
"""


def ecrire(tmp_path, contenu: str) -> Path:
    chemin = tmp_path / "config.yaml"
    chemin.write_text(contenu, encoding="utf-8")
    return chemin


def cas(config_valide: str, remplacement: tuple[str, str]) -> str:
    """Remplace un fragment du YAML valide pour fabriquer un cas invalide."""
    ancien, nouveau = remplacement
    assert ancien in config_valide, f"fragment introuvable : {ancien!r}"
    return config_valide.replace(ancien, nouveau)


@pytest.mark.parametrize("fragment", [
    ("fournisseur: ollama", "fournisseur: groq"),
    ("defaut: ollama", "defaut: openai"),
    ("chaine: [tensorx, mistral, ollama]", "chaine: [tensorx, groq]"),
])
def test_fournisseur_inconnu_refuse(tmp_path, fragment):
    with pytest.raises(ConfigError, match="fournisseur inconnu"):
        charger_config(ecrire(tmp_path, cas(CONFIG_VALIDE, fragment)))


@pytest.mark.parametrize("condition", ["donnee_max: D9", "action_max: A7", "destination_max: T4"])
def test_niveau_axe_invalide_refuse(tmp_path, condition):
    yaml_invalide = cas(CONFIG_VALIDE, ("quand: {}", f"quand: {{ {condition} }}"))
    with pytest.raises(ConfigError, match="niveau d'axe invalide"):
        charger_config(ecrire(tmp_path, yaml_invalide))


def test_condition_inconnue_refusee(tmp_path):
    yaml_invalide = cas(CONFIG_VALIDE, ("quand: {}", "quand: { gravite: true }"))
    with pytest.raises(ConfigError, match="condition inconnue"):
        charger_config(ecrire(tmp_path, yaml_invalide))


def test_condition_non_booléenne_refusee(tmp_path):
    yaml_invalide = cas(CONFIG_VALIDE, ("quand: {}", "quand: { sensible: oui }"))
    with pytest.raises(ConfigError, match="booléen"):
        charger_config(ecrire(tmp_path, yaml_invalide))


def test_config_minimale_valide(tmp_path):
    conf = charger_config(ecrire(tmp_path, CONFIG_VALIDE))
    assert conf.chaine_fallback == ["tensorx", "mistral", "ollama"]
    # Défauts de privacy : ollama/tensorx privés, mistral cloud public.
    assert conf.fournisseurs["ollama"].prive_seulement is True
    assert conf.fournisseurs["tensorx"].prive_seulement is True
    assert conf.fournisseurs["mistral"].prive_seulement is False


def test_config_livrée_valide():
    """La config livrée avec le noyau doit charger sans erreur."""
    conf = charger_config(CHEMIN_CONFIG_LIVRÉE)
    assert conf.fournisseurs["mistral"].prive_seulement is False
    assert conf.chaine_fallback == ["tensorx", "mistral", "ollama"]
