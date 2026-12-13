"""Décision rendue par le moteur de politique (C2), consommée par le noyau
et les acteurs : classes d'axes D/A/T, niveau de confirmation C0-C3,
gardes applicables, prompts système à injecter, route autorisée."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .schema import NIVEAUX_AXES, NIVEAUX_CONFIRMATION


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RouteAutorisee(_Base):
    """Route autorisée pour la requête.

    - `prive_uniquement` : seuls les fournisseurs privés peuvent la traiter ;
    - `fournisseur_force` : fournisseur imposé, prioritaire sur la matrice
      du noyau (garde strict) ;
    - `fournisseurs_autorises` : liste blanche de fournisseurs pour cette
      requête, fallback compris (None = pas de restriction au-delà du
      reste de la route) ;
    - `destination_bloquee` : l'action visée ne doit jamais être exécutée
      vers sa destination (garde strict).
    """

    prive_uniquement: bool = False
    fournisseur_force: str | None = None
    fournisseurs_autorises: list[str] | None = None
    destination_bloquee: bool = False


class GardeInfo(_Base):
    """Garde applicable à la requête (identifiée, jamais exécutée ici)."""

    regle_id: str
    type: str


class PromptExtrait(_Base):
    """Extrait de prompt système issu d'une règle jugement, injecté aux
    acteurs. Sévérité paramétrable : basse / moyenne / haute."""

    regle_id: str
    severite: str
    texte: str


class Decision(_Base):
    """Sortie de `politique(requête, contexte) -> décision`.

    Au doute de classification : `doute=True` et `sensible=True` (routage
    privé) — jamais de refus, jamais d'avertissement : la décision ne
    possède volontairement AUCUN état de refus.
    """

    donnee: str
    action: str
    destination: str
    confirmation: str
    sensible: bool
    doute: bool
    destination_nom: str | None = None
    action_type: str | None = None
    # C3 rédactionnel/sensible : le brouillon doit être transmis à
    # l'appareil (TTS ou affichage) pour relecture avant confirmation.
    relecture_brouillon: bool = False
    gardes: list[GardeInfo] = Field(default_factory=list)
    prompts_systeme: list[PromptExtrait] = Field(default_factory=list)
    route: RouteAutorisee = Field(default_factory=RouteAutorisee)
    regles_declenchees: list[str] = Field(default_factory=list)

    @field_validator("donnee")
    @classmethod
    def _axe_donnee(cls, v: str) -> str:
        assert v in NIVEAUX_AXES["donnee"], f"niveau de donnée invalide : {v!r}"
        return v

    @field_validator("action")
    @classmethod
    def _axe_action(cls, v: str) -> str:
        assert v in NIVEAUX_AXES["action"], f"niveau d'action invalide : {v!r}"
        return v

    @field_validator("destination")
    @classmethod
    def _axe_destination(cls, v: str) -> str:
        assert v in NIVEAUX_AXES["destination"], f"niveau de destination invalide : {v!r}"
        return v

    @field_validator("confirmation")
    @classmethod
    def _confirmation(cls, v: str) -> str:
        assert v in NIVEAUX_CONFIRMATION, f"niveau de confirmation invalide : {v!r}"
        return v
