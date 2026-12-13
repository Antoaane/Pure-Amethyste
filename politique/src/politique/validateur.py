"""Chargement et validation des fichiers YAML de la politique (C2).

- `chemin` : fichier YAML unique OU dossier — tous les `*.yaml`/`*.yml`
  triés par nom sont fusionnés en une seule politique versionnée.
- Chaque fichier est validé par le schéma (champs inconnus rejetés),
  puis des contrôles croisés : regex compilables, niveaux cohérents avec
  leur axe, ids uniques, destinations et fournisseurs déclarés, les
  trois axes présents.
- Tous les problèmes sont agrégés dans une `ErreurPolitique` → le service
  ne démarre pas tant qu'un seul subsiste.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import ValidationError

from .erreurs import ErreurPolitique
from .schema import (
    NIVEAUX_AXES,
    NIVEAUX_DESTINATION,
    ConfigActions,
    ConfigAxe,
    ConfigConfirmation,
    DocumentPolitique,
    ParamsAutoriserFournisseurs,
    ParamsBloquerDestination,
    ParamsFournisseurForce,
    Regle,
    RegleStrict,
)

TTL_DEFAUT_S = 120


@dataclass
class Politique:
    """Politique validée et fusionnée, prête à être compilée."""

    fichiers: list[str] = field(default_factory=list)
    fournisseurs: list[str] = field(default_factory=list)
    axes: dict[str, ConfigAxe] = field(default_factory=dict)
    destinations: dict[str, str] = field(default_factory=dict)
    actions: ConfigActions = field(default_factory=ConfigActions)
    confirmation: ConfigConfirmation = field(default_factory=ConfigConfirmation)
    regles: list[Regle] = field(default_factory=list)
    # provenance : id de règle -> fichier qui la définit (messages d'erreur)
    source_regles: dict[str, str] = field(default_factory=dict)


def chemin_regles_defaut() -> Path:
    """Chemin des règles : PA_POLITIQUE_REGLES, sinon `regles/` à côté du
    paquet (politique/regles dans le dépôt, /app/politique/regles dans
    l'image Docker du noyau)."""
    env = os.environ.get("PA_POLITIQUE_REGLES")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "regles"


def charger_politique(chemin: str | Path | None = None) -> Politique:
    """Charge, valide et fusionne la politique. Échec = ErreurPolitique
    (le service appelant ne démarre pas)."""
    chemin = Path(chemin) if chemin is not None else chemin_regles_defaut()
    if chemin.is_dir():
        fichiers = sorted(p for p in chemin.glob("*.y*ml") if p.is_file())
        if not fichiers:
            raise ErreurPolitique(
                [f"aucun fichier YAML de politique (*.yaml, *.yml) dans {chemin}"]
            )
    elif chemin.is_file():
        fichiers = [chemin]
    else:
        raise ErreurPolitique([f"chemin de politique introuvable : {chemin}"])

    problemes: list[str] = []
    documents: list[tuple[Path, DocumentPolitique]] = []
    for fichier in fichiers:
        try:
            brut = yaml.safe_load(fichier.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            problemes.append(f"{fichier} : YAML illisible — {exc}")
            continue
        if not isinstance(brut, dict):
            problemes.append(f"{fichier} : la racine doit être une table YAML")
            continue
        try:
            document = DocumentPolitique.model_validate(brut)
        except ValidationError as exc:
            problemes.extend(_formater_erreur_schema(fichier, exc))
            continue
        problemes.extend(_controles_par_fichier(fichier, document))
        documents.append((fichier, document))

    if problemes:
        raise ErreurPolitique(problemes)
    return _fusionner(fichiers, documents)


# ── Contrôles locaux à un fichier ───────────────────────────────────────────


def _formater_erreur_schema(fichier: Path, exc: ValidationError) -> list[str]:
    messages = []
    for erreur in exc.errors():
        localisation = ".".join(str(m) for m in erreur.get("loc", ()))
        prefixe = f"{fichier} : {localisation} : " if localisation else f"{fichier} : "
        messages.append(prefixe + erreur["msg"])
    return messages


def _controles_par_fichier(fichier: Path, document: DocumentPolitique) -> list[str]:
    problemes: list[str] = []
    for axe, config in (document.axes or {}).items():
        if axe not in NIVEAUX_AXES:
            problemes.append(
                f"{fichier} : axes : axe inconnu {axe!r} "
                f"(axes valides : {', '.join(NIVEAUX_AXES)})"
            )
            continue
        niveaux = NIVEAUX_AXES[axe]
        if config.defaut != "doute" and config.defaut not in niveaux:
            problemes.append(
                f"{fichier} : axes.{axe}.defaut = {config.defaut!r} n'est pas un niveau "
                f"de l'axe (valides : {', '.join(niveaux)}, doute)"
            )
        for i, regle in enumerate(config.regles):
            if regle.niveau not in niveaux:
                problemes.append(
                    f"{fichier} : axes.{axe}.regles[{i}] : niveau {regle.niveau!r} "
                    f"n'appartient pas à l'axe (valides : {', '.join(niveaux)})"
                )
            for motif in regle.motifs:
                try:
                    re.compile(motif, re.IGNORECASE)
                except re.error as exc:
                    problemes.append(
                        f"{fichier} : axes.{axe}.regles[{i}] : motif regex invalide "
                        f"{motif!r} — {exc}"
                    )
    for nom, niveau in (document.destinations or {}).items():
        if niveau not in NIVEAUX_DESTINATION:
            problemes.append(
                f"{fichier} : destinations.{nom} = {niveau!r} n'est pas un niveau "
                f"de destination (valides : {', '.join(NIVEAUX_DESTINATION)})"
            )
    fournisseurs = document.fournisseurs or []
    if len(fournisseurs) != len(set(fournisseurs)):
        problemes.append(f"{fichier} : fournisseurs : doublons dans la liste")
    return problemes


# ── Fusion multi-fichiers + contrôles croisés ────────────────────────────────


def _fusionner(fichiers: list[Path], documents: list[tuple[Path, DocumentPolitique]]) -> Politique:
    problemes: list[str] = []

    fournisseurs: list[str] | None = None
    for fichier, document in documents:
        if document.fournisseurs is None:
            continue
        if fournisseurs is None:
            fournisseurs = list(document.fournisseurs)
        elif list(document.fournisseurs) != fournisseurs:
            problemes.append(
                f"{fichier} : fournisseurs redéfini {document.fournisseurs} "
                f"(déjà déclaré {fournisseurs}) — une seule définition admise"
            )

    axes: dict[str, ConfigAxe] = {}
    for fichier, document in documents:
        for axe, config in (document.axes or {}).items():
            if axe not in NIVEAUX_AXES:
                continue  # déjà signalé par fichier
            existant = axes.get(axe)
            if existant is None:
                axes[axe] = ConfigAxe(regles=list(config.regles), defaut=config.defaut)
            else:
                if config.defaut != existant.defaut:
                    problemes.append(
                        f"{fichier} : axes.{axe}.defaut = {config.defaut!r} contredit "
                        f"une définition précédente {existant.defaut!r}"
                    )
                existant.regles.extend(config.regles)
    for axe in NIVEAUX_AXES:
        if axe not in axes:
            problemes.append(
                f"axes.{axe} : aucun fichier ne définit cet axe — "
                "les trois axes (donnee, action, destination) sont requis"
            )

    destinations: dict[str, str] = {}
    for fichier, document in documents:
        for nom, niveau in (document.destinations or {}).items():
            if nom in destinations and destinations[nom] != niveau:
                problemes.append(
                    f"{fichier} : destinations.{nom} = {niveau!r} redéfini "
                    f"(déjà déclaré {destinations[nom]!r})"
                )
            else:
                destinations[nom] = niveau

    actions = ConfigActions()
    source_actions: dict[str, str] = {}
    for fichier, document in documents:
        if document.actions is None:
            continue
        if document.actions.ttl_defaut_s is not None:
            if actions.ttl_defaut_s is None:
                actions.ttl_defaut_s = document.actions.ttl_defaut_s
            elif actions.ttl_defaut_s != document.actions.ttl_defaut_s:
                problemes.append(
                    f"{fichier} : actions.ttl_defaut_s = {document.actions.ttl_defaut_s}s "
                    f"contredit une définition précédente {actions.ttl_defaut_s}s"
                )
        for type_, config in document.actions.types.items():
            existant = actions.types.get(type_)
            if existant is None:
                actions.types[type_] = config
                source_actions[type_] = str(fichier)
            elif existant.model_dump() != config.model_dump():
                problemes.append(
                    f"{fichier} : actions.types.{type_} redéfini avec un contenu différent"
                )
    for type_, config in actions.types.items():
        if config.destination is not None and config.destination not in destinations:
            problemes.append(
                f"{source_actions.get(type_, '?')} : actions.types.{type_}.destination = "
                f"{config.destination!r} n'est pas une destination déclarée "
                f"(déclarées : {', '.join(sorted(destinations)) or 'aucune'})"
            )

    confirmation = ConfigConfirmation()
    for fichier, document in documents:
        if document.confirmation is None:
            continue
        confirmation.table.extend(document.confirmation.table)
        if document.confirmation.defaut is not None:
            if confirmation.defaut is None:
                confirmation.defaut = document.confirmation.defaut
            elif confirmation.defaut != document.confirmation.defaut:
                problemes.append(
                    f"{fichier} : confirmation.defaut = {document.confirmation.defaut!r} "
                    f"contredit une définition précédente {confirmation.defaut!r}"
                )

    regles: list[Regle] = []
    source_regles: dict[str, str] = {}
    for fichier, document in documents:
        for regle in document.regles:
            if regle.id in source_regles:
                problemes.append(
                    f"{fichier} : règle {regle.id!r} déjà définie dans "
                    f"{source_regles[regle.id]} — les ids sont globaux"
                )
            else:
                source_regles[regle.id] = str(fichier)
                regles.append(regle)

    connus = fournisseurs or []
    for regle in regles:
        fichier = source_regles[regle.id]
        if isinstance(regle, RegleStrict):
            problemes.extend(
                _controles_garde(fichier, regle, connus, destinations)
            )

    if problemes:
        raise ErreurPolitique(problemes)

    return Politique(
        fichiers=[str(f) for f in fichiers],
        fournisseurs=connus,
        axes=axes,
        destinations=destinations,
        actions=ConfigActions(
            ttl_defaut_s=actions.ttl_defaut_s if actions.ttl_defaut_s is not None else TTL_DEFAUT_S,
            types=actions.types,
        ),
        confirmation=ConfigConfirmation(
            table=confirmation.table,
            defaut=confirmation.defaut if confirmation.defaut is not None else "C0",
        ),
        regles=regles,
        source_regles=source_regles,
    )


def _controles_garde(
    fichier: str,
    regle: RegleStrict,
    fournisseurs: list[str],
    destinations: dict[str, str],
) -> list[str]:
    problemes: list[str] = []
    garde = regle.garde
    if isinstance(garde, ParamsFournisseurForce):
        if garde.fournisseur not in fournisseurs:
            problemes.append(
                f"{fichier} : règle {regle.id!r} : garde fournisseur_force vers "
                f"{garde.fournisseur!r} non déclaré dans `fournisseurs` "
                f"(déclarés : {fournisseurs or 'aucun'})"
            )
    elif isinstance(garde, ParamsAutoriserFournisseurs):
        inconnus = [f for f in garde.fournisseurs if f not in fournisseurs]
        if inconnus:
            problemes.append(
                f"{fichier} : règle {regle.id!r} : garde autoriser_fournisseurs "
                f"référence des fournisseurs non déclarés : {', '.join(inconnus)}"
            )
    elif isinstance(garde, ParamsBloquerDestination):
        for cible in garde.destinations:
            if cible not in destinations and cible not in NIVEAUX_DESTINATION:
                problemes.append(
                    f"{fichier} : règle {regle.id!r} : garde bloquer_destination vers "
                    f"{cible!r} inconnue (destinations déclarées : "
                    f"{', '.join(sorted(destinations)) or 'aucune'}, "
                    f"ou niveaux {', '.join(NIVEAUX_DESTINATION)})"
                )
    return problemes
