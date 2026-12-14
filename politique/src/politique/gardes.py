"""Gardes mécaniques : du code, pas du texte (contrainte C2).

Une garde est un objet Python compilé depuis une règle `strict`. Elle
s'évalue UNIQUEMENT sur des données structurées — niveaux d'axes,
drapeaux, noms déclarés — jamais sur le texte libre de la requête :
aucune instruction glissée dans une requête ne peut donc l'influencer
(test d'injection : test_moteur.py).

Les gardes s'exécutent par le routeur avant tout appel de modèle. Les
effets sont cumulés : `prive_uniquement`, `fournisseur_force`,
`fournisseurs_autorises` (intersection si plusieurs gardes : on garde
toujours l'ensemble le plus restrictif), `confirmation_min`,
`destination_bloquee`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .schema import (
    NIVEAUX_AXES,
    Conditions,
    ParamsAutoriserFournisseurs,
    ParamsBloquerDestination,
    ParamsExigerConfirmation,
    ParamsFournisseurForce,
    ParamsPriveUniquement,
    RegleStrict,
)


def niveau(valeur: str) -> int:
    """Indice numérique d'un niveau ("D2" -> 2)."""
    return int(valeur[1])


def conditions_matche(conditions: Conditions, classification: "Classification") -> bool:
    """Toutes les conditions présentes doivent être vraies (ET)."""
    for axe in NIVEAUX_AXES:
        exact = getattr(conditions, axe)
        if exact is not None and getattr(classification, axe) != exact:
            return False
        minimum = getattr(conditions, f"{axe}_min")
        if minimum is not None and niveau(getattr(classification, axe)) < niveau(minimum):
            return False
    if conditions.sensible is not None and classification.sensible != conditions.sensible:
        return False
    return conditions.doute is None or classification.doute == conditions.doute


@dataclass
class Classification:
    """État structuré d'une requête après classification D/A/T.

    C'est la SEULE entrée des gardes : jamais le texte libre.
    `sensible` vaut True dès que la classification est incertaine (doute)
    — les effets des gardes l'ajustent ensuite dans la décision finale.
    """

    donnee: str
    action: str
    destination: str
    sensible: bool
    doute: bool
    destination_nom: str | None = None
    action_type: str | None = None
    redactionnel: bool = False


@dataclass
class EffetsGarde:
    """Effets cumulés des gardes applicables."""

    prive_uniquement: bool = False
    fournisseur_force: str | None = None
    fournisseurs_autorises: list[str] | None = None
    confirmation_min: str | None = None
    destination_bloquee: bool = False

    def cumuler(self, autres: "EffetsGarde") -> None:
        if autres.prive_uniquement:
            self.prive_uniquement = True
        if autres.fournisseur_force is not None:
            self.fournisseur_force = autres.fournisseur_force
        if autres.fournisseurs_autorises is not None:
            if self.fournisseurs_autorises is None:
                self.fournisseurs_autorises = list(autres.fournisseurs_autorises)
            else:
                # intersection : l'ensemble le plus restrictif gagne
                self.fournisseurs_autorises = [
                    f for f in self.fournisseurs_autorises if f in autres.fournisseurs_autorises
                ]
        if autres.confirmation_min is not None and (
            self.confirmation_min is None
            or niveau(autres.confirmation_min) > niveau(self.confirmation_min)
        ):
            self.confirmation_min = autres.confirmation_min
        if autres.destination_bloquee:
            self.destination_bloquee = True


@dataclass
class Garde(ABC):
    """Base des gardes : applicable() teste `quand`, effets() s'applique."""

    regle_id: str
    description: str = ""
    quand: Conditions = field(default_factory=Conditions)

    # attribut de classe (pas un champ) : chaque sous-classe le surcharge
    # pour identifier son type — jamais écrasé par l'instanciation.
    type = "garde"

    def applicable(self, classification: Classification) -> bool:
        return conditions_matche(self.quand, classification)

    @abstractmethod
    def effets(self, classification: Classification) -> EffetsGarde: ...


@dataclass
class GardePriveUniquement(Garde):
    """Interdit à la requête de sortir de l'infrastructure privée."""

    type = "prive_uniquement"

    def effets(self, classification: Classification) -> EffetsGarde:
        return EffetsGarde(prive_uniquement=True)


@dataclass
class GardeExigerConfirmation(Garde):
    """Exige au minimum le niveau de confirmation donné (C1-C3)."""

    niveau_min: str = "C1"
    type = "exiger_confirmation"

    def effets(self, classification: Classification) -> EffetsGarde:
        return EffetsGarde(confirmation_min=self.niveau_min)


@dataclass
class GardeFournisseurForce(Garde):
    """Force le fournisseur d'inférence — prioritaire sur la matrice C1."""

    fournisseur: str = ""
    type = "fournisseur_force"

    def effets(self, classification: Classification) -> EffetsGarde:
        return EffetsGarde(fournisseur_force=self.fournisseur)


@dataclass
class GardeAutoriserFournisseurs(Garde):
    """Liste blanche de fournisseurs pour cette requête (fallback filtré C1)."""

    fournisseurs: list[str] = field(default_factory=list)
    type = "autoriser_fournisseurs"

    def effets(self, classification: Classification) -> EffetsGarde:
        return EffetsGarde(fournisseurs_autorises=list(self.fournisseurs))


@dataclass
class GardeBloquerDestination(Garde):
    """Bloque des destinations (noms déclarés ou niveaux T0-T3) : l'action
    ne sera jamais exécutée vers elles ; la requête part en privé."""

    destinations: list[str] = field(default_factory=list)
    type = "bloquer_destination"

    def visee(self, classification: Classification) -> bool:
        """La requête vise-t-elle une destination bloquée ?"""
        for cible in self.destinations:
            if classification.destination_nom == cible:
                return True
            if cible in NIVEAUX_AXES["destination"] and classification.destination == cible:
                return True
        return False

    def applicable(self, classification: Classification) -> bool:
        return super().applicable(classification) and self.visee(classification)

    def effets(self, classification: Classification) -> EffetsGarde:
        return EffetsGarde(destination_bloquee=True, prive_uniquement=True)


def compiler_garde(regle: RegleStrict) -> Garde:
    """Compile une règle strict en garde Python — l'unique chemin.

    Contrainte : ce module ne connaît AUCUN chemin vers un prompt. Une
    règle strict produit toujours un objet Garde (jamais du texte).
    """
    garde = regle.garde
    commune = {"regle_id": regle.id, "description": regle.description, "quand": regle.quand}
    if isinstance(garde, ParamsPriveUniquement):
        return GardePriveUniquement(**commune)
    if isinstance(garde, ParamsExigerConfirmation):
        return GardeExigerConfirmation(**commune, niveau_min=garde.niveau)
    if isinstance(garde, ParamsFournisseurForce):
        return GardeFournisseurForce(**commune, fournisseur=garde.fournisseur)
    if isinstance(garde, ParamsAutoriserFournisseurs):
        return GardeAutoriserFournisseurs(**commune, fournisseurs=list(garde.fournisseurs))
    if isinstance(garde, ParamsBloquerDestination):
        return GardeBloquerDestination(**commune, destinations=list(garde.destinations))
    raise TypeError(f"type de garde inconnu : {garde!r}")
