"""Interface avec le moteur de politique (C2) et politique factice de repli.

Le noyau appelle `politique.requete_vers_decision(requete, contexte)` et
respecte la décision rendue. Deux modes :

- `politique` : le vrai moteur C2 (paquet `politique/` du dépôt) — règles
  YAML versionnées, gardes strict en code, actions en attente ;
- `factice` : repli déterministe pour le développement sans C2 installé.
"""

from dataclasses import dataclass

from .decision import Decision

MOTS_SENSIBLES = (
    "mot de passe", "code", "banque", "santé", "médical", "adresse",
    "argent", "facture", "domotique", "caméra",
)
MOTS_LOURDS = ("résume", "analyse", "traduis", "rédige", "rapport", "compare")


@dataclass
class Requete:
    session_id: str
    device_id: str
    text: str
    locale: str = "fr-FR"


class MoteurPolitique:
    """Contrat attendu de C2 : politique(requête, contexte) -> décision."""

    def requete_vers_decision(self, requete: Requete, contexte: dict) -> Decision:
        raise NotImplementedError


class PolitiqueFactice(MoteurPolitique):
    """Politique de repli déterministe, configurable pour les tests."""

    def __init__(self, decision_fixe: Decision | None = None) -> None:
        self.decision_fixe = decision_fixe

    def requete_vers_decision(self, requete: Requete, contexte: dict) -> Decision:
        if self.decision_fixe is not None:
            return self.decision_fixe
        texte = requete.text.lower()
        sensible = any(m in texte for m in MOTS_SENSIBLES)
        lourd = any(m in texte for m in MOTS_LOURDS) and not sensible
        return Decision(
            donnee="D2" if sensible else "D1",
            action="A1",
            destination="T1",
            confirmation="C1" if sensible else "C0",
            sensible=sensible,
            lourd=lourd,
        )


def moteur_depuis_mode(
    mode: str,
    chemin_regles: str | None = None,
    fournisseurs_connus: list[str] | None = None,
) -> MoteurPolitique:
    if mode == "factice":
        return PolitiqueFactice()
    if mode == "politique":
        return MoteurPolitiqueReelle.depuis_regles(chemin_regles, fournisseurs_connus)
    raise ValueError(f"Mode de politique inconnu : {mode!r} (modes valides : factice, politique)")


class MoteurPolitiqueReelle(MoteurPolitique):
    """Adaptateur du vrai moteur C2 (paquet `politique`) vers le contrat du noyau.

    Le moteur C2 rend une décision complète (axes D/A/T, confirmation,
    gardes applicables, prompts système, route autorisée) ; cet
    adaptateur la projette dans la `Decision` du noyau consommée par la
    matrice et le routeur. Il expose aussi le magasin des actions en
    attente (endpoints /v1/pending montés par l'API).

    `lourd` reste une heuristique de routage du noyau (matrice C1) : ce
    n'est pas un axe de sensibilité, la politique C2 ne le classe pas.
    """

    def __init__(self, moteur_c2, magasin_actions) -> None:
        self.moteur_c2 = moteur_c2
        self.magasin_actions = magasin_actions

    @classmethod
    def depuis_regles(
        cls,
        chemin_regles: str | None = None,
        fournisseurs_connus: list[str] | None = None,
    ) -> "MoteurPolitiqueReelle":
        try:
            from politique import MagasinActions, MoteurPolitique, charger_politique, compiler
        except ImportError as exc:  # import tardif : le noyau marche seul en mode factice
            raise RuntimeError(
                "mode de politique 'politique' : le paquet `politique` (chantier C2) "
                "n'est pas installé — `pip install -e politique` (voir docs/politique.md)"
            ) from exc

        politique = charger_politique(chemin_regles)
        compilee = compiler(politique)
        _verifier_fournisseurs(compilee, fournisseurs_connus)
        return cls(MoteurPolitique(compilee), MagasinActions.depuis_compilee(compilee))

    def requete_vers_decision(self, requete: Requete, contexte: dict) -> Decision:
        decision_c2 = self.moteur_c2.requete_vers_decision(requete, contexte or {})
        texte = requete.text.lower()
        lourd = any(m in texte for m in MOTS_LOURDS) and not decision_c2.sensible
        return Decision(
            donnee=decision_c2.donnee,
            action=decision_c2.action,
            destination=decision_c2.destination,
            confirmation=decision_c2.confirmation,
            sensible=decision_c2.sensible,
            lourd=lourd,
            # garde mécanique : une route forcée ne peut pas être contournée
            fournisseur_force=decision_c2.route.fournisseur_force,
            fallback_autorise=decision_c2.route.fournisseurs_autorises,
            regle=",".join(decision_c2.regles_declenchees) or None,
        )


def _verifier_fournisseurs(compilee, fournisseurs_connus: list[str] | None) -> None:
    """Sécurité mécanique de démarrage : une garde C2 qui force ou liste
    un fournisseur inconnu du noyau est une erreur de configuration —
    on échoue immédiatement plutôt que de router au hasard."""
    if not fournisseurs_connus:
        return
    connus = set(fournisseurs_connus)
    for garde in compilee.gardes:
        type_garde = garde.type
        if type_garde == "fournisseur_force" and garde.fournisseur not in connus:
            raise ValueError(
                f"politique : la garde {garde.regle_id!r} force le fournisseur "
                f"inconnu du noyau {garde.fournisseur!r} "
                f"(fournisseurs du noyau : {', '.join(sorted(connus))})"
            )
        if type_garde == "autoriser_fournisseurs":
            inconnus = [f for f in garde.fournisseurs if f not in connus]
            if inconnus:
                raise ValueError(
                    f"politique : la garde {garde.regle_id!r} autorise des fournisseurs "
                    f"inconnus du noyau : {', '.join(inconnus)} "
                    f"(fournisseurs du noyau : {', '.join(sorted(connus))})"
                )
