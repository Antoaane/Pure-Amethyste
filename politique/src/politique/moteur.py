"""Moteur de politique (C2) : politique(requête, contexte) -> décision.

Pipeline par requête :
1. classification sur les trois axes — Donnée D0-D3, Action A0-A3,
   Destination T0-T3 — à partir des motifs de la politique (regex
   insensibles à la casse, versionnées) et du contexte structuré
   (type d'action, destination visée) ;
2. gardes strict exécutées mécaniquement (du code, jamais du texte) ;
3. niveau de confirmation C0-C3 : maximum du défaut, de toutes les
   entrées de la table qui matchent, des exigences des gardes, et de la
   contrainte structurelle C3 des actions rédactionnelles/sensibles ;
4. extraits de prompt système des règles jugement dont les conditions
   matchent (injectés ensuite aux acteurs).

Au doute de classification (règle marquée `doute`, défaut d'axe
`doute`, type d'action ou destination inconnu du contexte) : la décision
force le routage vers le privé. Jamais de refus, jamais d'avertissement
à l'utilisateur — la décision ne possède volontairement aucun état de
refus.
"""

from pydantic import BaseModel, ConfigDict, Field

from .compilateur import PolitiqueCompilee
from .decision import Decision, GardeInfo, RouteAutorisee
from .gardes import (
    Classification,
    EffetsGarde,
    conditions_matche,
)
from .schema import NIVEAUX_AXES, NIVEAUX_CONFIRMATION


class Requete(BaseModel):
    """Requête entrante, transmise par le noyau (types pydantic, contrat C2)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    text: str
    locale: str = "fr-FR"


class Contexte(BaseModel):
    """Contexte structuré de la requête.

    `action_type` : type d'action exécutable/rédactionnel déclaré dans la
    politique (mail, note, domotique...) — inconnu => doute => privé.
    `destination` : destination nommée visée par l'action — même règle.
    Les champs supplémentaires (métadonnées du noyau) sont acceptés et
    ignorés par le moteur.
    """

    model_config = ConfigDict(extra="allow")

    action_type: str | None = None
    destination: str | None = None
    surfaces: list[str] = Field(default_factory=list)


class MoteurPolitique:
    """Contrat C2 : requete_vers_decision(requete, contexte) -> decision."""

    def __init__(self, politique: PolitiqueCompilee) -> None:
        self.politique = politique

    def requete_vers_decision(
        self,
        requete: Requete,
        contexte: Contexte | dict | None = None,
    ) -> Decision:
        if not isinstance(requete, Requete):
            requete = Requete.model_validate(requete, from_attributes=True)
        if not isinstance(contexte, Contexte):
            contexte = Contexte.model_validate(contexte or {})

        classification = self._classifier(requete.text, contexte)
        effets, gardes = self._appliquer_gardes(classification)
        classification.sensible = (
            classification.sensible or effets.prive_uniquement or effets.destination_bloquee
        )
        confirmation, relecture = self._niveau_confirmation(classification, effets)
        prompts = [
            prompt.extrait
            for prompt in self.politique.prompts
            if conditions_matche(prompt.conditions, classification)
        ]

        return Decision(
            donnee=classification.donnee,
            action=classification.action,
            destination=classification.destination,
            confirmation=confirmation,
            sensible=classification.sensible,
            doute=classification.doute,
            destination_nom=classification.destination_nom,
            action_type=classification.action_type,
            relecture_brouillon=relecture,
            gardes=[GardeInfo(regle_id=g.regle_id, type=g.type) for g in gardes],
            prompts_systeme=prompts,
            route=RouteAutorisee(
                prive_uniquement=classification.sensible,
                fournisseur_force=effets.fournisseur_force,
                fournisseurs_autorises=effets.fournisseurs_autorises,
                destination_bloquee=effets.destination_bloquee,
            ),
            regles_declenchees=[g.regle_id for g in gardes] + [p.regle_id for p in prompts],
        )

    # ── Classification ──────────────────────────────────────────────────────

    def _classifier(self, texte: str, contexte: Contexte) -> Classification:
        donnee, doute_donnee = self._classer_axe("donnee", texte)
        action, doute_action = self._classer_axe("action", texte)
        destination, doute_destination = self._classer_axe("destination", texte)

        destination_nom: str | None = None
        redactionnel = False
        action_type = contexte.action_type
        if action_type is not None:
            config = self.politique.actions.get(action_type)
            if config is None:
                # type d'action inconnu de la politique : au doute -> privé
                doute_action = True
                action = self._maximum("action", action, NIVEAUX_AXES["action"][-1])
            else:
                action = self._maximum("action", action, config.niveau_action)
                redactionnel = config.redactionnel
                if config.destination is not None:
                    destination_nom = config.destination
                    destination = self._maximum(
                        "destination", destination, self.politique.destinations[config.destination]
                    )
        if contexte.destination is not None:
            niveau_vise = self.politique.destinations.get(contexte.destination)
            if niveau_vise is None:
                # destination inconnue de la politique : au doute -> privé
                doute_destination = True
                destination = self._maximum(
                    "destination", destination, NIVEAUX_AXES["destination"][-1]
                )
            else:
                destination_nom = contexte.destination
                destination = self._maximum("destination", destination, niveau_vise)

        doute = doute_donnee or doute_action or doute_destination
        return Classification(
            donnee=donnee,
            action=action,
            destination=destination,
            sensible=doute,
            doute=doute,
            destination_nom=destination_nom,
            action_type=action_type,
            redactionnel=redactionnel,
        )

    def _classer_axe(self, axe: str, texte: str) -> tuple[str, bool]:
        """Niveau de l'axe pour le texte + drapeau de doute.

        Le niveau retenu est le PLUS ÉLEVÉ parmi les motifs qui matchent ;
        le doute est déclenché si l'un quelconque des motifs matchés est
        marqué `doute`. Sans correspondance : `defaut` de l'axe, ou doute
        si `defaut: doute`.
        """
        niveaux = NIVEAUX_AXES[axe]
        correspondances = [
            (motif.niveau, motif.doute)
            for motif in self.politique.motifs.get(axe, [])
            if motif.pattern.search(texte)
        ]
        if correspondances:
            niveau = max(niveaux.index(n) for n, _ in correspondances)
            doute = any(d for _, d in correspondances)
            return niveaux[niveau], doute
        defaut = self.politique.defauts.get(axe, "doute")
        if defaut == "doute":
            return niveaux[-1], True
        return defaut, False

    def _maximum(self, axe: str, courant: str, autre: str) -> str:
        """Le niveau le plus élevé des deux (sécurité au maximum)."""
        niveaux = NIVEAUX_AXES[axe]
        return autre if niveaux.index(autre) > niveaux.index(courant) else courant

    # ── Gardes ──────────────────────────────────────────────────────────────

    def _appliquer_gardes(
        self, classification: Classification
    ) -> tuple[EffetsGarde, list]:
        """Évalue TOUTES les gardes sur la classification (jamais le texte
        libre), cumule leurs effets. Pas de chaînage : chaque garde voit
        l'état de la classification avant gardes."""
        effets = EffetsGarde()
        applicables = []
        for garde in self.politique.gardes:
            if garde.applicable(classification):
                applicables.append(garde)
                effets.cumuler(garde.effets(classification))
        return effets, applicables

    # ── Confirmation ─────────────────────────────────────────────────────────

    def _niveau_confirmation(
        self, classification: Classification, effets: EffetsGarde
    ) -> tuple[str, bool]:
        """Niveau C0-C3 : maximum du défaut, des entrées de la table qui
        matchent, des exigences des gardes. Retourne (niveau, relecture)."""
        niveau = self.politique.confirmation_defaut
        for conditions, cible in self.politique.confirmation_table:
            if conditions_matche(conditions, classification):
                niveau = self._max_confirmation(niveau, cible)
        if effets.confirmation_min is not None:
            niveau = self._max_confirmation(niveau, effets.confirmation_min)

        # Contrainte structurelle (spec n°8) : toute action rédactionnelle
        # ou sensible exige C3 — le brouillon part à l'appareil pour
        # relecture (TTS ou affichage) avant confirmation.
        relecture = False
        if classification.action_type is not None and (
            classification.redactionnel or classification.sensible
        ):
            niveau = "C3"
            relecture = True
        return niveau, relecture

    def _max_confirmation(self, courant: str, autre: str) -> str:
        if NIVEAUX_CONFIRMATION.index(autre) > NIVEAUX_CONFIRMATION.index(courant):
            return autre
        return courant
