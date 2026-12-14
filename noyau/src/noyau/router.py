"""Cœur du noyau : évaluation politique -> matrice -> fournisseur -> fallback.

Les gardes de politique s'exécutent avant tout appel de modèle. Quand un
fournisseur échoue, le noyau émet `pending_confirmation` (type
`fallback_bascule`) et n'appelle le fournisseur suivant qu'après
confirmation. Jamais de bascule silencieuse.

Mémoire (C3) : quand elle est active, le routeur enrichit le contexte
(faits pertinents + derniers échanges, injection dans les messages du
fournisseur), archive chaque requête et chaque réponse en JSONL
append-only, et note les échanges interrompus. La mémoire est LOCALE :
elle ne sort jamais du NUC autrement que par le fournisseur que la
politique a autorisé ; et un échec mémoire ne casse jamais le routage
(journalisé `memoire_erreur`).

Contrainte de politique (C1.bis) : la séquence essayée pour une requête est
filtrée par la décision — `fallback_autorise` (liste blanche, remplie par C2)
et `sensible` (seuls les fournisseurs `prive_seulement` de la config peuvent
la traiter). Une requête sensible ne peut donc jamais aboutir à un
fournisseur non privé, même après confirmations successives.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from . import journal
from .config import Config
from .confirmations import GestionnaireConfirmations
from .decision import NIVEAUX_AXES, Decision
from .politique import MoteurPolitique, Requete
from .providers import Provider, ProviderError

if TYPE_CHECKING:  # import d'annotation uniquement : le paquet C3 est optionnel
    from memoire import Memoire

NIVEAUX_D = NIVEAUX_AXES["donnee"]


def resoudre_fournisseur(decision: Decision, matrice: dict) -> str:
    """Mappe la décision de la politique vers un fournisseur de la matrice.

    Une garde strict (`fournisseur_force`) prime toujours sur la matrice :
    elle ne peut pas être contournée par le contenu de la requête. Elle ne
    prime pas sur la contrainte de politique (privé/autorisé), filtrée
    ensuite par `Routeur.sequence`.
    """
    if decision.fournisseur_force:
        return decision.fournisseur_force
    for regle in matrice.get("regles", []):
        quand = regle.get("quand", {})
        if not regle_matche(decision, quand):
            continue
        return regle["fournisseur"]
    return matrice.get("defaut", "ollama")


def regle_matche(decision: Decision, quand: dict) -> bool:
    """Conditions acceptées : sensible, lourd, donnee_max, action_max,
    destination_max. `*_max` : le niveau de la décision sur l'axe doit être
    inférieur ou égal au seuil (D0-D3 / A0-A3 / T0-T3)."""
    if "sensible" in quand and decision.sensible is not bool(quand["sensible"]):
        return False
    if "lourd" in quand and decision.lourd is not bool(quand["lourd"]):
        return False
    for cle in ("donnee_max", "action_max", "destination_max"):
        if cle not in quand:
            continue
        axe = cle.removesuffix("_max")
        niveaux = NIVEAUX_AXES[axe]
        seuil = niveaux.index(quand[cle])
        val = getattr(decision, axe)
        if val not in niveaux or niveaux.index(val) > seuil:
            return False
    return True


class Routeur:
    def __init__(
        self,
        config: Config,
        providers: dict[str, Provider],
        politique: MoteurPolitique,
        confirmations: GestionnaireConfirmations,
        memoire: "Memoire | None" = None,
    ) -> None:
        self.config = config
        self.providers = providers
        self.politique = politique
        self.confirmations = confirmations
        self.memoire = memoire

    def _memoire_protegee(self, methode: str, *args):
        """La mémoire ne doit jamais casser le routage : tout échec est
        journalisé (`memoire_erreur`) et la requête suit son chemin.
        Retourne le résultat de l'appel, ou None si échec/mémoire absente."""
        if self.memoire is None:
            return None
        try:
            return getattr(self.memoire, methode)(*args)
        except Exception as exc:  # noqa: BLE001 — résilience volontaire
            journal.evenement("memoire_erreur", raison=str(exc))
            return None

    def _declencher_fait(self, requete: Requete, decision: Decision) -> None:
        """C3.bis : formulation explicite de mémorisation (« retiens que… »)
        -> fait local. Déterministe (regex, aucun modèle), protégé, et
        journalisé — jamais le contenu brut d'un fait SENSIBLE en log
        (seulement sa longueur et son kind).

        Le fait ne va nulle part d'autre que la base locale : il suit la
        route politique de la requête, jamais un fournisseur de plus.
        """
        from memoire import extraire_fait  # import tardif : C3 optionnel

        extraction = extraire_fait(requete.text, self.config.memoire_formulations)
        if extraction is None:
            return
        resultat = self._memoire_protegee(
            "enregistrer_fait",
            {**extraction, "source_session": requete.session_id},
        )
        if resultat is None:
            return  # échec mémoire déjà journalisé (memoire_erreur)
        fait, cree = resultat
        champs = {"kind": fait.kind, "caracteres": len(fait.content), "cree": cree}
        if decision.sensible:
            journal.evenement("fait_enregistre", **champs)
        else:
            journal.evenement("fait_enregistre", contenu=fait.content, **champs)

    def _enrichir_contexte(self, requete: Requete, contexte: dict) -> dict:
        """Faits pertinents + derniers échanges, prêts pour le prompt du
        fournisseur. Exécuté dans un thread (SQLite + lecture d'archive)."""
        historique = self.memoire.contexte_recent(
            requete.session_id, self.config.memoire_contexte_n
        )
        faits = self.memoire.faits_pertinents(
            requete.text, self.config.memoire_faits_limite
        )
        enrichi = dict(contexte or {})
        enrichi["memoire"] = {
            "historique": historique,
            "faits": [fait.content for fait in faits],
        }
        return enrichi

    def _fournisseur_autorise(self, nom: str, decision: Decision) -> bool:
        """Une requête ne peut être traitée que par un fournisseur autorisé
        par sa décision : liste blanche `fallback_autorise` si remplie, et
        fournisseurs privés si la requête est sensible."""
        if decision.fallback_autorise is not None and nom not in decision.fallback_autorise:
            return False
        if decision.sensible:
            conf = self.config.fournisseurs.get(nom)
            if conf is None or not conf.prive_seulement:
                return False
        return True

    def sequence(self, principal: str, decision: Decision | None = None) -> list[str]:
        """Fournisseur principal puis chaîne de fallback, sans doublon.

        La contrainte de politique filtre la séquence ENTIERE (principal
        compris) : si le principal choisi par la matrice n'est pas autorisé,
        la séquence part du premier fournisseur autorisé de la chaîne.
        """
        candidats = [principal] + [
            p for p in self.config.chaine_fallback if p != principal
        ]
        vus: set[str] = set()
        suite: list[str] = []
        for nom in candidats:
            if nom in vus:
                continue
            vus.add(nom)
            if decision is not None and not self._fournisseur_autorise(nom, decision):
                continue
            suite.append(nom)
        return suite

    async def traiter(self, requete: Requete, contexte: dict | None = None) -> AsyncIterator[dict]:
        contexte = contexte or {}
        debut = time.perf_counter()
        statut = "erreur"
        fournisseur_final: str | None = None
        decision: Decision | None = None
        reponse_accumulee: list[str] = []
        evenement_assistant_ecrit = False

        try:
            journal.evenement(
                "requete_recue",
                session_id=requete.session_id,
                device_id=requete.device_id,
                locale=requete.locale,
                caracteres=len(requete.text),
            )
            # Garde : la politique s'exécute avant tout appel de modèle.
            decision = await asyncio.to_thread(
                self.politique.requete_vers_decision, requete, contexte
            )
            journal.evenement(
                "decision",
                session_id=requete.session_id,
                donnee=decision.donnee,
                action=decision.action,
                destination=decision.destination,
                confirmation=decision.confirmation,
                sensible=decision.sensible,
                lourd=decision.lourd,
            )
            # ── Mémoire (C3) : enrichissement local puis archivage de la
            # requête. Ordre : lire le contexte PASSÉ, puis écrire la
            # requête courante — le fournisseur reçoit le texte et les
            # échanges précédents, jamais la requête en double.
            if self.memoire is not None:
                try:
                    contexte = await asyncio.to_thread(
                        self._enrichir_contexte, requete, contexte
                    )
                except Exception as exc:  # noqa: BLE001 — jamais casser le routage
                    journal.evenement("memoire_erreur", raison=f"contexte : {exc}")
                self._memoire_protegee(
                    "ajouter_evenement",
                    requete.session_id,
                    {
                        "role": "user",
                        "content": requete.text,
                        "device_id": requete.device_id,
                        "meta": {
                            "locale": requete.locale,
                            "confirmation": decision.confirmation,
                        },
                    },
                )
                # C3.bis : « retiens que… » -> fait local (deterministe)
                self._declencher_fait(requete, decision)
            principal = resoudre_fournisseur(decision, self.config.matrice)
            fournisseurs = self.sequence(principal, decision)
            if not fournisseurs:
                journal.evenement(
                    "fournisseur_choisi", principal=None, sequence=[],
                    contrainte="aucun fournisseur autorisé par la décision",
                )
                statut = "aucun_fournisseur_autorise"
                yield _err("aucun_fournisseur_autorise")
                yield {"type": "done"}
                return
            journal.evenement(
                "fournisseur_choisi",
                principal=fournisseurs[0],
                sequence=fournisseurs,
            )

            for i, nom in enumerate(fournisseurs):
                provider = self.providers.get(nom)
                if provider is None:
                    fournisseur_final = nom
                    statut = "fournisseur_inconnu"
                    yield _err(f"fournisseur_inconnu:{nom}")
                    yield {"type": "done"}
                    return
                tokens_emis = 0
                try:
                    async for morceau in provider.stream(requete.text, contexte):
                        reponse_accumulee.append(morceau)
                        tokens_emis += 1
                        yield {"type": "token", "text": morceau}
                    fournisseur_final = nom
                    statut = "done"
                    # réponse complète : archivée AVANT le done (un crash
                    # du client juste après ne perd pas l'échange)
                    self._memoire_protegee(
                        "ajouter_evenement",
                        requete.session_id,
                        {
                            "role": "assistant",
                            "content": "".join(reponse_accumulee),
                            "device_id": requete.device_id,
                            "meta": {"fournisseur": nom},
                        },
                    )
                    evenement_assistant_ecrit = True
                    yield {"type": "done", "fournisseur": nom}
                    return
                except ProviderError as exc:
                    journal.evenement(
                        "panne_fournisseur",
                        session_id=requete.session_id,
                        fournisseur=nom,
                        raison=str(exc),
                        tokens_emis=tokens_emis,
                    )
                    reste = fournisseurs[i + 1:]
                    if not reste:
                        fournisseur_final = nom
                        statut = "fournisseur_indisponible"
                        yield _err(f"fournisseur_indisponible:{nom}: {exc}")
                        yield {"type": "done"}
                        return
                    suivant = reste[0]
                    conf = self.confirmations.creer(
                        "fallback_bascule",
                        {
                            "depuis": nom,
                            "vers": suivant,
                            "raison": str(exc),
                            "session_id": requete.session_id,
                        },
                    )
                    journal.evenement(
                        "confirmation_demandee",
                        session_id=requete.session_id,
                        id=conf.id,
                        type="fallback_bascule",
                        depuis=nom,
                        vers=suivant,
                    )
                    yield {
                        "type": "pending_confirmation",
                        "id": conf.id,
                        "confirmation_type": "fallback_bascule",
                        "payload": conf.payload,
                    }
                    reponse = await self.confirmations.attendre(conf)
                    if reponse is None:
                        journal.evenement("confirmation_expiree", id=conf.id, depuis=nom, vers=suivant)
                        fournisseur_final = nom
                        statut = "confirmation_timeout"
                        yield _err("confirmation_timeout")
                        yield {"type": "done"}
                        return
                    if not reponse:
                        journal.evenement("confirmation_refusee", id=conf.id, depuis=nom, vers=suivant)
                        fournisseur_final = nom
                        statut = "fallback_refuse"
                        yield _err("fallback_refuse")
                        yield {"type": "done"}
                        return
                    journal.evenement("confirmation_acceptee", id=conf.id, depuis=nom, vers=suivant)
                    if tokens_emis:
                        # Des tokens partiels du fournisseur tombé sont déjà
                        # dans le flux : le client (C6/C7) écarte le texte
                        # partiel à la réception de cet événement.
                        reponse_accumulee.clear()  # la mémoire n'archive pas les ordures
                        yield {"type": "token_reset", "depuis": nom, "vers": suivant}
                    # confirmé : itération suivante => fournisseur suivant
        finally:
            # échange interrompu (erreur, timeout, refus) : trace système —
            # l'historique reste complet côté mémoire
            if self.memoire is not None and not evenement_assistant_ecrit:
                self._memoire_protegee(
                    "ajouter_evenement",
                    requete.session_id,
                    {
                        "role": "system",
                        "content": f"échange interrompu : {statut}",
                        "device_id": requete.device_id,
                        "meta": {"statut": statut, "fournisseur": fournisseur_final},
                    },
                )
            if decision is not None:
                journal.evenement(
                    "requete_terminee",
                    session_id=requete.session_id,
                    statut=statut,
                    fournisseur=fournisseur_final,
                    donnee=decision.donnee,
                    action=decision.action,
                    destination=decision.destination,
                    confirmation=decision.confirmation,
                    sensible=decision.sensible,
                    lourd=decision.lourd,
                    duree_ms=round((time.perf_counter() - debut) * 1000, 1),
                )
            else:
                journal.evenement(
                    "requete_terminee",
                    session_id=requete.session_id,
                    statut=statut,
                    fournisseur=fournisseur_final,
                    duree_ms=round((time.perf_counter() - debut) * 1000, 1),
                )


def _err(message: str) -> dict:
    return {"type": "error", "message": message}
