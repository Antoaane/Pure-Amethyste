"""API mémoire pour le noyau (C3) — façade unique `Memoire`.

- `ajouter_evenement(session_id, evenement)` : archive un événement JSONL
  (append-only, flush par événement) ;
- `contexte_recent(session_id, n)` : derniers échanges de la session,
  prêts pour le prompt ({role, content}, ordre chronologique) ;
- `faits_pertinents(requete, limite)` : faits partageant des mots-clés
  avec la requête (recherche locale, LIKE sur contenu normalisé) ;
- `enregistrer_fait(fait)` : ajoute/met à jour, idempotent sur le
  contenu ;
- `sauvegarder_chat(session_id, chemin_notes)` : export Markdown de la
  session dans `chemin_notes/chats/`.

Architecture retenue (documentée dans docs/memoire.md) : **API Python
interne** — le paquet `memoire` est importé par le noyau, pas de service
HTTP. Un seul écrivain SQLite (le processus noyau), pas de saut réseau
sur le chemin de chaque requête, dossier `data/` déjà monté. La mémoire
n'émet AUCUN réseau : les données de contexte ne sortent du NUC qu'à
travers le noyau et la politique (C2).
"""

import os
from pathlib import Path

from .archives import Archives
from .chat import exporter
from .contexte import BaseFaits
from .erreurs import SessionInconnue
from .schema import Evenement, Fait

DOSSIER_DEFAUT = "data"
ENV_DOSSIER = "PA_MEMOIRE_DATA"


class Memoire:
    """Façade mémoire : archives JSONL + base de faits + export chat."""

    def __init__(
        self,
        chemin_history: str | Path,
        chemin_contexte: str | Path,
        chemin_notes: str | Path,
    ) -> None:
        self.archives = Archives(chemin_history)
        self.faits = BaseFaits(chemin_contexte)
        self.chemin_notes = Path(chemin_notes)

    @classmethod
    def depuis_dossier(cls, dossier: str | Path | None = None) -> "Memoire":
        """Construit la mémoire sur un dossier `data/` : PA_MEMOIRE_DATA,
        sinon `data` relatif au répertoire de travail (conteneur : /app)."""
        base = dossier or os.environ.get(ENV_DOSSIER) or DOSSIER_DEFAUT
        base = Path(base)
        return cls(
            chemin_history=base / "history",
            chemin_contexte=base / "context" / "context.db",
            chemin_notes=base / "notes",
        )

    # ── API pour le noyau ────────────────────────────────────────────────────

    def ajouter_evenement(self, session_id: str, evenement: Evenement | dict) -> Evenement:
        """Archive un événement de la session (flush immédiat)."""
        if isinstance(evenement, Evenement):
            evenement = evenement.model_copy(update={"session_id": session_id})
        else:
            evenement = Evenement.model_validate({**evenement, "session_id": session_id})
        return self.archives.ajouter(evenement)

    def lire_session(self, session_id: str) -> list[Evenement]:
        """La session complète, relisible (intégrité contrôlée)."""
        return self.archives.lire(session_id)

    def contexte_recent(self, session_id: str, n: int = 10) -> list[dict]:
        """Les n derniers échanges user/assistant, ordre chronologique,
        prêts pour le prompt : [{"role": "user", "content": "…"}]."""
        echanges = [
            e
            for e in self.archives.lire(session_id)
            if e.role in ("user", "assistant") and e.content.strip()
        ]
        return [{"role": e.role, "content": e.content} for e in echanges[-n:]]

    def faits_pertinents(self, requete: str, limite: int = 5) -> list[Fait]:
        """Faits de contexte pertinents pour la requête (mots-clés)."""
        return self.faits.pertinents(requete, limite)

    def enregistrer_fait(self, fait: Fait | dict) -> tuple[Fait, bool]:
        """Retient un fait — idempotent sur le contenu (jamais de doublon).
        Retourne (fait, créé)."""
        if not isinstance(fait, Fait):
            fait = Fait.model_validate(fait)
        return self.faits.enregistrer(fait)

    def sauvegarder_chat(self, session_id: str, chemin_notes: str | Path | None = None) -> Path:
        """Exporte la session en Markdown « chat » dans notes/chats/."""
        evenements = self.archives.lire(session_id)
        if not evenements:
            raise SessionInconnue(
                f"aucune archive pour la session {session_id!r} — rien à exporter"
            )
        return exporter(evenements, session_id, chemin_notes or self.chemin_notes)
