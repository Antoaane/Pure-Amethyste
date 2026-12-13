"""Chargement de la configuration du noyau (YAML unique, rechargée à chaud)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ConfigFournisseur:
    nom: str
    base_url: str | None = None
    model: str = "default"
    keep_alive: str = "5m"
    api_key_env: str | None = None


@dataclass
class Config:
    matrice: dict = field(default_factory=dict)
    chaine_fallback: list[str] = field(default_factory=list)
    confirmation_timeout_s: int = 120
    fournisseurs: dict[str, ConfigFournisseur] = field(default_factory=dict)
    politique_mode: str = "factice"


def charger_config(chemin: str | Path) -> Config:
    chemin = Path(chemin)
    data: dict[str, Any] = yaml.safe_load(chemin.read_text(encoding="utf-8"))

    routeur = data.get("routeur", {})
    fournisseurs: dict[str, ConfigFournisseur] = {}
    ollama = routeur.get("ollama", {})
    fournisseurs["ollama"] = ConfigFournisseur(
        nom="ollama",
        base_url=ollama.get("base_url"),
        model=ollama.get("model", "qwen3-4b"),
        keep_alive=ollama.get("keep_alive", "5m"),
    )
    for nom in ("tensorx", "mistral"):
        f = routeur.get(nom, {})
        fournisseurs[nom] = ConfigFournisseur(
            nom=nom,
            base_url=f.get("base_url"),
            model=f.get("model", "default"),
            api_key_env=f.get("api_key_env"),
        )

    fallback = data.get("fallback", {})
    return Config(
        matrice=data.get("matrice", {}),
        chaine_fallback=list(fallback.get("chaine", ["tensorx", "mistral", "ollama"])),
        confirmation_timeout_s=int(fallback.get("confirmation_timeout_s", 120)),
        fournisseurs=fournisseurs,
        politique_mode=data.get("politique", {}).get("mode", "factice"),
    )
