"""Base de contexte locale SQLite (C3) : `data/context/context.db`.

Table `faits` (schéma de la spec + colonne dérivée de recherche) :

    id             INTEGER PRIMARY KEY AUTOINCREMENT
    kind           TEXT    -- preference | fait | decision (libre)
    content        TEXT    -- le fait, tel que tapé/énoncé
    content_norm   TEXT    -- dérivé : minuscules, accents pliés (recherche)
    source_session TEXT
    created_at     TEXT    -- ISO 8601 UTC
    updated_at     TEXT
    confidence     REAL    -- 0..1

Contraintes : SQLite **uniquement local** (jamais dans un dossier
synchronisé — data/context reste sur le NUC, stratégie de backup locale),
UNIQUE(content) pour l'idempotence : enregistrer deux fois le même fait
ne crée jamais de doublon (mise à jour de updated_at, source_session et
confidence = max).

Connexions : une connexion SQLite par opération (le noyau appelle via
des threads distincts ; sqlite3 interdit le partage entre threads) ;
WAL activé à l'initialisation. Recherche : LIKE sur `content_norm` —
insensible à la casse et aux accents, suffisant au MVP (pas d'embedding).
"""

import sqlite3
from pathlib import Path

from .schema import Fait, maintenant, normaliser

_MOTIFS_STOP = {
    "les", "des", "une", "aux", "que", "qui", "quoi", "quel", "quelle",
    "quels", "quelles", "quand", "comment", "pourquoi", "combien", "dans",
    "sur", "avec", "pour", "pas", "plus", "est", "sont", "mon", "ma", "mes",
    "son", "sa", "ses", "the", "and", "this", "that", "comme", "tout",
    "tous", "etais", "etait", "sais", "peux", "veux", "fait", "faire",
}
LONGUEUR_MIN_MOT = 3
MAX_MOTS = 10


def mots_cles(requete: str) -> list[str]:
    """Mots-clés de recherche : minuscules, accents pliés, sans stopwords,
    dédupliqués, max 10, longueur >= 3."""
    mots: list[str] = []
    vus: set[str] = set()
    for mot in normaliser(requete).split():
        propre = mot.strip(".,;:!?«»()[]{}\"'’-")
        if len(propre) < LONGUEUR_MIN_MOT or propre in _MOTIFS_STOP or propre in vus:
            continue
        vus.add(propre)
        mots.append(propre)
    return mots[:MAX_MOTS]


def _echapper_like(mot: str) -> str:
    """% et _ littéraux dans un LIKE ... ESCAPE '\\'."""
    return mot.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class BaseFaits:
    """Magasin des faits de contexte (SQLite local)."""

    def __init__(self, chemin_db: str | Path) -> None:
        self.chemin = Path(chemin_db)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        with self._connexion() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS faits (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind           TEXT NOT NULL DEFAULT 'fait',
                    content        TEXT NOT NULL UNIQUE,
                    content_norm   TEXT NOT NULL,
                    source_session TEXT,
                    created_at     TEXT NOT NULL,
                    updated_at     TEXT NOT NULL,
                    confidence     REAL NOT NULL DEFAULT 1.0
                );
                CREATE INDEX IF NOT EXISTS idx_faits_updated ON faits(updated_at DESC);
                """
            )

    def _connexion(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.chemin, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    # ── Enregistrement (idempotent sur le contenu) ──────────────────────────

    def enregistrer(self, fait: Fait) -> tuple[Fait, bool]:
        """Ajoute le fait ou met à jour le fait de même contenu.

        Idempotent sur le contenu : jamais de doublon. Retourne
        (fait_enregistré, créé).
        """
        maintenant_iso = maintenant().isoformat()
        norm = normaliser(fait.content)
        with self._connexion() as conn:
            existant = conn.execute(
                "SELECT * FROM faits WHERE content = ?", (fait.content,)
            ).fetchone()
            if existant is None:
                curseur = conn.execute(
                    """INSERT INTO faits
                       (kind, content, content_norm, source_session,
                        created_at, updated_at, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        fait.kind,
                        fait.content,
                        norm,
                        fait.source_session,
                        maintenant_iso,
                        maintenant_iso,
                        fait.confidence,
                    ),
                )
                ident = curseur.lastrowid
                cree = True
            else:
                curseur = conn.execute(
                    """UPDATE faits
                       SET updated_at = ?,
                           source_session = COALESCE(?, source_session),
                           confidence = MAX(confidence, ?),
                           kind = CASE WHEN ? != 'fait' THEN ? ELSE kind END
                       WHERE id = ?""",
                    (
                        maintenant_iso,
                        fait.source_session,
                        fait.confidence,
                        fait.kind,
                        fait.kind,
                        existant["id"],
                    ),
                )
                ident = existant["id"]
                cree = False
            ligne = conn.execute("SELECT * FROM faits WHERE id = ?", (ident,)).fetchone()
        return _en_fait(ligne), cree

    # ── Recherche par mots-clés ──────────────────────────────────────────────

    def pertinents(self, requete: str, limite: int = 5) -> list[Fait]:
        """Faits dont le contenu partage au moins un mot-clé de la requête,
        classés par nombre de mots partagés puis par fraîcheur (updated_at).
        LIKE sur la colonne normalisée : insensible à la casse et aux
        accents (MVP — pas d'embedding)."""
        mots = mots_cles(requete)
        if not mots:
            return []
        params = {f"m{i}": f"%{_echapper_like(mot)}%" for i, mot in enumerate(mots)}
        where = " OR ".join(
            f"content_norm LIKE :m{i} ESCAPE '\\'" for i in range(len(mots))
        )
        score = " + ".join(
            f"(CASE WHEN content_norm LIKE :m{i} ESCAPE '\\' THEN 1 ELSE 0 END)"
            for i in range(len(mots))
        )
        sql = (
            f"SELECT * FROM faits WHERE ({where}) "
            f"ORDER BY ({score}) DESC, updated_at DESC LIMIT :limite"
        )
        with self._connexion() as conn:
            lignes = conn.execute(sql, {**params, "limite": limite}).fetchall()
        return [_en_fait(ligne) for ligne in lignes]

    def tous(self, limite: int = 100) -> list[Fait]:
        """Tous les faits (fraîcheur d'abord) — inspection/debug."""
        with self._connexion() as conn:
            lignes = conn.execute(
                "SELECT * FROM faits ORDER BY updated_at DESC LIMIT ?", (limite,)
            ).fetchall()
        return [_en_fait(ligne) for ligne in lignes]


def _en_fait(ligne: sqlite3.Row) -> Fait:
    return Fait.model_validate(
        {
            "id": ligne["id"],
            "kind": ligne["kind"],
            "content": ligne["content"],
            "source_session": ligne["source_session"],
            "created_at": ligne["created_at"],
            "updated_at": ligne["updated_at"],
            "confidence": ligne["confidence"],
        }
    )
