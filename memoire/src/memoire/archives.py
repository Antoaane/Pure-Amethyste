"""Archives froides JSONL (C3) : `data/history/YYYY/MM/session-<uuid>.jsonl`.

- Un fichier par session, **append-only** : jamais de réécriture d'une
  archive existante (ouverture en mode « a », uniquement des ajouts).
- **Épinglage du mois** : le dossier `YYYY/MM` est celui du PREMIER
  événement de la session ; les événements suivants retombent toujours
  sur le même fichier, même à cheval sur deux mois (un fichier par
  session, spec n°1). Le fichier est retrouvé par balayage au premier
  accès d'un processus, puis mis en cache.
- **Flush après chaque événement** : un crash du processus ne perd au
  pire que l'événement en cours d'écriture (ligne partielle finale).
- **Intégrité à la lecture** : une dernière ligne partielle (crash en
  cours) est ignorée ; une ligne corrompue au milieu est une archive
  abîmée -> `ErreurMemoire` explicite.
"""

import json
from datetime import datetime
from pathlib import Path

from .erreurs import ErreurMemoire
from .schema import Evenement, identifiant_session, maintenant


class Archives:
    """Écriture et relecture des archives d'une session."""

    def __init__(self, chemin_racine: str | Path) -> None:
        self.racine = Path(chemin_racine)
        self._chemins: dict[str, Path] = {}

    # ── Chemins ──────────────────────────────────────────────────────────────

    def chemin_session(self, session_id: str, ts: datetime | None = None) -> Path:
        """Chemin du fichier d'archive d'une session (épinglé au premier
        événement). Ne crée pas le fichier."""
        if session_id in self._chemins:
            return self._chemins[session_id]
        ident = identifiant_session(session_id)
        nom = f"session-{ident}.jsonl"
        existant = sorted(self.racine.glob(f"*/*/{nom}"))
        if existant:
            chemin = existant[0]
        else:
            moment = ts or maintenant()
            chemin = self.racine / f"{moment.year:04d}" / f"{moment.month:02d}" / nom
        self._chemins[session_id] = chemin
        return chemin

    # ── Écriture (append-only, flush par événement) ─────────────────────────

    def ajouter(self, evenement: Evenement) -> Evenement:
        """Ajoute un événement : ouverture en mode ajout, écriture,
        flush explicite, fermeture. Aucune réécriture de lignes passées."""
        chemin = self.chemin_session(evenement.session_id, ts=evenement.ts)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        with open(chemin, "a", encoding="utf-8", newline="\n") as fichier:
            fichier.write(evenement.ligne() + "\n")
            # flush après CHAQUE événement : un crash ne perd au pire que
            # l'événement en cours — jamais les événements déjà flushés.
            fichier.flush()
        return evenement

    # ── Lecture ──────────────────────────────────────────────────────────────

    def lire(self, session_id: str) -> list[Evenement]:
        """Relit la session complète. Toute ligne corrompue au milieu
        lève `ErreurMemoire` ; une dernière ligne partielle (crash pendant
        l'écriture) est ignorée silencieusement : l'événement en cours est
        perdu, jamais les précédents."""
        chemin = self.chemin_session(session_id)
        if not chemin.exists():
            return []
        lignes = chemin.read_text(encoding="utf-8").splitlines()
        evenements: list[Evenement] = []
        index_derniere = max(
            (i for i, ligne in enumerate(lignes) if ligne.strip()), default=None
        )
        for i, ligne in enumerate(lignes):
            if not ligne.strip():
                continue
            try:
                evenements.append(Evenement.model_validate(json.loads(ligne)))
            except (ValueError, json.JSONDecodeError) as exc:
                if i == index_derniere:
                    break  # ligne partielle finale : crash en cours d'écriture
                raise ErreurMemoire(
                    f"archive corrompue — {chemin}, ligne {i + 1} illisible : {exc}"
                ) from exc
        return evenements
