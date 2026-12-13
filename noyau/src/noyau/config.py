"""Chargement de la configuration du noyau (YAML unique, rechargée à chaud)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .decision import NIVEAUX_AXES


class ConfigError(Exception):
    """Configuration invalide : le noyau refuse de démarrer avec ce message."""


@dataclass
class ConfigFournisseur:
    nom: str
    base_url: str | None = None
    model: str = "default"
    keep_alive: str = "5m"
    api_key_env: str | None = None
    # Un fournisseur privé s'exécute hors cloud public (local ou BYOK dédié).
    # Une requête sensible ne peut jamais le quitter (spec C1.bis n°2) :
    # le routeur filtre la séquence sur ce drapeau. Défaut prudent : non privé.
    prive_seulement: bool = False


@dataclass
class Config:
    matrice: dict = field(default_factory=dict)
    chaine_fallback: list[str] = field(default_factory=list)
    confirmation_timeout_s: int = 120
    fournisseurs: dict[str, ConfigFournisseur] = field(default_factory=dict)
    politique_mode: str = "factice"
    # chemin des règles C2 (mode `politique`) : None = défaut du paquet
    # (politique/regles, ou PA_POLITIQUE_REGLES)
    politique_regles: str | None = None
    # ── Mémoire (C3) ──
    memoire_active: bool = False
    # dossier data/ : None = PA_MEMOIRE_DATA, sinon "data" relatif au cwd
    memoire_data: str | None = None
    memoire_contexte_n: int = 10   # derniers échanges réinjectés dans le prompt
    memoire_faits_limite: int = 5   # faits pertinents max par requête


def _valider_matrice(matrice: dict, fournisseurs: dict[str, ConfigFournisseur]) -> None:
    connus = set(fournisseurs)
    for regle in matrice.get("regles", []):
        nom_regle = regle.get("nom", "<sans nom>")
        f = regle.get("fournisseur")
        if f not in connus:
            raise ConfigError(
                f"matrice : la règle {nom_regle!r} référence le fournisseur inconnu {f!r} "
                f"(fournisseurs connus : {', '.join(sorted(connus))})"
            )
        _valider_quand(nom_regle, regle.get("quand", {}))
    defaut = matrice.get("defaut", "ollama")
    if defaut not in connus:
        raise ConfigError(
            f"matrice : le défaut {defaut!r} est un fournisseur inconnu "
            f"(fournisseurs connus : {', '.join(sorted(connus))})"
        )


def _valider_quand(nom_regle: str, quand: dict) -> None:
    for cle, valeur in quand.items():
        if cle in ("sensible", "lourd"):
            if not isinstance(valeur, bool):
                raise ConfigError(
                    f"matrice : la règle {nom_regle!r} attend un booléen pour {cle!r}, "
                    f"reçu {valeur!r}"
                )
        elif cle in ("donnee_max", "action_max", "destination_max"):
            axe = cle.removesuffix("_max")
            niveaux = NIVEAUX_AXES[axe]
            if valeur not in niveaux:
                raise ConfigError(
                    f"matrice : la règle {nom_regle!r} a un niveau d'axe invalide : "
                    f"{cle}={valeur!r} (niveaux valides : {', '.join(niveaux)})"
                )
        else:
            raise ConfigError(
                f"matrice : condition inconnue {cle!r} dans la règle {nom_regle!r} "
                f"(conditions valides : sensible, lourd, donnee_max, action_max, destination_max)"
            )


def charger_config(chemin: str | Path) -> Config:
    chemin = Path(chemin)
    data: dict[str, Any] = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}

    routeur = data.get("routeur", {})
    fournisseurs: dict[str, ConfigFournisseur] = {}
    ollama = routeur.get("ollama", {})
    fournisseurs["ollama"] = ConfigFournisseur(
        nom="ollama",
        base_url=ollama.get("base_url"),
        model=ollama.get("model", "qwen3-4b"),
        keep_alive=ollama.get("keep_alive", "5m"),
        prive_seulement=bool(ollama.get("prive_seulement", True)),
    )
    for nom, prive_defaut in (("tensorx", True), ("mistral", False)):
        f = routeur.get(nom, {})
        fournisseurs[nom] = ConfigFournisseur(
            nom=nom,
            base_url=f.get("base_url"),
            model=f.get("model", "default"),
            api_key_env=f.get("api_key_env"),
            prive_seulement=bool(f.get("prive_seulement", prive_defaut)),
        )

    fallback = data.get("fallback", {})
    chaine = list(fallback.get("chaine", ["tensorx", "mistral", "ollama"]))
    connus = set(fournisseurs)
    for nom in chaine:
        if nom not in connus:
            raise ConfigError(
                f"fallback : la chaîne référence le fournisseur inconnu {nom!r} "
                f"(fournisseurs connus : {', '.join(sorted(connus))})"
            )

    matrice = data.get("matrice", {})
    _valider_matrice(matrice, fournisseurs)

    section_politique = data.get("politique", {})
    section_memoire = data.get("memoire", {})
    return Config(
        matrice=matrice,
        chaine_fallback=chaine,
        confirmation_timeout_s=int(fallback.get("confirmation_timeout_s", 120)),
        fournisseurs=fournisseurs,
        politique_mode=section_politique.get("mode", "factice"),
        politique_regles=section_politique.get("regles"),
        memoire_active=bool(section_memoire.get("active", False)),
        memoire_data=section_memoire.get("data"),
        memoire_contexte_n=int(section_memoire.get("contexte_n", 10)),
        memoire_faits_limite=int(section_memoire.get("faits_limite", 5)),
    )
