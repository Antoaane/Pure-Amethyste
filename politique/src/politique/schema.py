"""Schéma YAML de la politique de sensibilité (chantier C2).

Format documenté dans docs/politique.md. Tout champ inconnu est rejeté
(`extra="forbid"`) : une politique versionnée n'est jamais interprétée en
silence, un identifiant mal orthographié est une erreur de validation.

Deux types de règles, structurellement distincts (union discriminée sur
`type`) :
- `strict`   : garde OBLIGATOIRE, compilée en code Python mécanique ;
- `jugement` : prompt OBLIGATOIRE, compilé en extrait de prompt système.

Un champ `type: strict` sans `garde`, ou `type: jugement` sans `prompt`,
est invalide : le compilateur ne peut jamais « retomber » sur l'autre
catégorie.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

NIVEAUX_DONNEE = ("D0", "D1", "D2", "D3")
NIVEAUX_ACTION = ("A0", "A1", "A2", "A3")
NIVEAUX_DESTINATION = ("T0", "T1", "T2", "T3")
NIVEAUX_AXES = {
    "donnee": NIVEAUX_DONNEE,
    "action": NIVEAUX_ACTION,
    "destination": NIVEAUX_DESTINATION,
}
NIVEAUX_CONFIRMATION = ("C0", "C1", "C2", "C3")
SEVERITES = ("basse", "moyenne", "haute")
VERSION_POLITIQUE = 1


def valider_niveau(valeur: str, niveaux: tuple[str, ...], champ: str) -> str:
    if valeur not in niveaux:
        raise ValueError(
            f"{champ} invalide : {valeur!r} (niveaux valides : {', '.join(niveaux)})"
        )
    return valeur


class _ModeleStrict(BaseModel):
    """Base commune : clés inconnues interdites, erreurs lisibles."""

    model_config = ConfigDict(extra="forbid")


# ── Conditions (quand:) ─────────────────────────────────────────────────────


class Conditions(_ModeleStrict):
    """Conditions sur la classification : niveaux exacts, seuils minimum,
    drapeaux. Toutes les conditions présentes doivent être vraies (ET).

    `*_min` : le niveau de la requête sur l'axe doit être supérieur ou égal
    au seuil (ex. `donnee_min: D2` matche D2, D3).
    """

    donnee: str | None = None
    donnee_min: str | None = None
    action: str | None = None
    action_min: str | None = None
    destination: str | None = None
    destination_min: str | None = None
    sensible: bool | None = None
    doute: bool | None = None

    @field_validator("donnee")
    @classmethod
    def _exact_donnee(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_DONNEE, "donnee")

    @field_validator("donnee_min")
    @classmethod
    def _min_donnee(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_DONNEE, "donnee_min")

    @field_validator("action")
    @classmethod
    def _exact_action(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_ACTION, "action")

    @field_validator("action_min")
    @classmethod
    def _min_action(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_ACTION, "action_min")

    @field_validator("destination")
    @classmethod
    def _exact_destination(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_DESTINATION, "destination")

    @field_validator("destination_min")
    @classmethod
    def _min_destination(cls, v: str | None) -> str | None:
        return v if v is None else valider_niveau(v, NIVEAUX_DESTINATION, "destination_min")


# ── Axes de classification ──────────────────────────────────────────────────


class RegleMotif(_ModeleStrict):
    """Motif (regex, insensible à la casse) -> niveau sur l'axe.

    `doute: true` : une requête qui matche ce motif est classée au niveau
    indiqué MAIS marquée incertaine — la décision force alors le routage
    vers le privé (jamais de refus, jamais d'avertissement).
    """

    motifs: list[str] = Field(min_length=1)
    # Format D0-D3 / A0-A3 / T0-T3 ; l'appartenance au bon axe est
    # vérifiée par le validateur (lui connaît le nom de l'axe).
    niveau: str = Field(pattern=r"^[DAT][0-3]$")
    doute: bool = False


class ConfigAxe(_ModeleStrict):
    """Règles de classification d'un axe + niveau par défaut.

    `defaut` : niveau appliqué quand aucun motif ne matche, ou `doute`
    (rien ne matche -> incertain -> routage privé).
    """

    regles: list[RegleMotif] = Field(default_factory=list)
    defaut: str = Field(pattern=r"^([DAT][0-3]|doute)$")


# ── Destinations nommées et types d'actions ─────────────────────────────────


class ConfigAction(_ModeleStrict):
    """Type d'action exécutable/rédactionnel (mail, note, domotique...).

    `destination` : nom d'une destination déclarée au niveau supérieur.
    `ttl_s` : durée de vie d'une action en attente de ce type (défaut si
    absent : `actions.ttl_defaut_s`).
    """

    redactionnel: bool = False
    niveau_action: str = "A1"
    destination: str | None = None
    ttl_s: int | None = Field(default=None, ge=0)

    @field_validator("niveau_action")
    @classmethod
    def _niveau_action(cls, v: str) -> str:
        return valider_niveau(v, NIVEAUX_ACTION, "niveau_action")


class ConfigActions(_ModeleStrict):
    """Types d'actions + TTL par défaut des actions en attente.

    `ttl_defaut_s` : None = non défini dans ce fichier (la fusion prend
    la première valeur définie, sinon 120 s).
    """

    ttl_defaut_s: int | None = Field(default=None, ge=0)
    types: dict[str, ConfigAction] = Field(default_factory=dict)


# ── Table de confirmation ───────────────────────────────────────────────────


class EntreeConfirmation(_ModeleStrict):
    """Entrée de la table : conditions matchées -> niveau EXIGÉ au minimum.

    Le niveau final est le maximum du défaut et de toutes les entrées
    matchées (jamais le minimum : on ne descend jamais une exigence).
    """

    quand: Conditions = Field(default_factory=Conditions)
    niveau: str

    @field_validator("niveau")
    @classmethod
    def _niveau(cls, v: str) -> str:
        return valider_niveau(v, NIVEAUX_CONFIRMATION, "niveau")


class ConfigConfirmation(_ModeleStrict):
    """Table de confirmation. `defaut` : None = non défini dans ce fichier
    (la fusion prend la première valeur définie, sinon C0)."""

    table: list[EntreeConfirmation] = Field(default_factory=list)
    defaut: str | None = Field(default=None, pattern=r"^C[0-3]$")


# ── Règles : strict (gardes) et jugement (prompts) ──────────────────────────


class ParamsPriveUniquement(_ModeleStrict):
    """Interdit à la requête de sortir de l'infrastructure privée."""

    type: Literal["prive_uniquement"]


class ParamsExigerConfirmation(_ModeleStrict):
    """Exige au minimum le niveau de confirmation donné (C1-C3)."""

    type: Literal["exiger_confirmation"]
    niveau: str

    @field_validator("niveau")
    @classmethod
    def _niveau(cls, v: str) -> str:
        if v == "C0":
            raise ValueError("exiger_confirmation C0 n'a pas de sens (utiliser C1, C2 ou C3)")
        return valider_niveau(v, NIVEAUX_CONFIRMATION, "niveau")


class ParamsFournisseurForce(_ModeleStrict):
    """Force le fournisseur d'inférence (doit être déclaré dans `fournisseurs`)."""

    type: Literal["fournisseur_force"]
    fournisseur: str


class ParamsAutoriserFournisseurs(_ModeleStrict):
    """Liste blanche : seuls ces fournisseurs peuvent traiter la requête."""

    type: Literal["autoriser_fournisseurs"]
    fournisseurs: list[str] = Field(min_length=1)


class ParamsBloquerDestination(_ModeleStrict):
    """Bloque les destinations nommées (ex. `internet`) ou les niveaux
    T0-T3 visés par la requête : l'action ne sera jamais exécutée vers
    elles, et la requête est traitée en privé."""

    type: Literal["bloquer_destination"]
    destinations: list[str] = Field(min_length=1)


GardeDef = Annotated[
    ParamsPriveUniquement | ParamsExigerConfirmation | ParamsFournisseurForce | ParamsAutoriserFournisseurs | ParamsBloquerDestination,
    Field(discriminator="type"),
]


class RegleStrict(_ModeleStrict):
    """Règle strict : TOUJOURS compilée en garde Python (du code).

    La garde est obligatoire : une règle strict sans garde est invalide,
    et le compilateur ne possède aucun chemin qui transformerait une règle
    strict en prompt.
    """

    id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    type: Literal["strict"]
    description: str = ""
    quand: Conditions = Field(default_factory=Conditions)
    garde: GardeDef


class RegleJugement(_ModeleStrict):
    """Règle jugement : compilée en extrait de prompt système, injecté aux
    acteurs quand les conditions matchent. Sévérité paramétrable."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    type: Literal["jugement"]
    description: str = ""
    severite: Literal["basse", "moyenne", "haute"] = "moyenne"
    quand: Conditions = Field(default_factory=Conditions)
    prompt: str = Field(min_length=1)


Regle = Annotated[RegleStrict | RegleJugement, Field(discriminator="type")]


# ── Document YAML (un fichier) ──────────────────────────────────────────────


class DocumentPolitique(_ModeleStrict):
    """Racine d'un fichier YAML de politique.

    Plusieurs fichiers peuvent être fusionnés (validateur) ; chaque
    section est optionnelle par fichier, mais la politique fusionnée doit
    définir les trois axes.
    """

    version: Literal[VERSION_POLITIQUE] = VERSION_POLITIQUE
    fournisseurs: list[str] | None = None
    axes: dict[str, ConfigAxe] | None = None
    destinations: dict[str, str] | None = None
    actions: ConfigActions | None = None
    confirmation: ConfigConfirmation | None = None
    regles: list[Regle] = Field(default_factory=list)
