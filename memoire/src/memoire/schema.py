"""Schémas de la mémoire (C3) : événement JSONL et fait de contexte.

Formats documentés dans docs/memoire.md.
"""

import re
import uuid
from datetime import UTC, datetime
from unicodedata import combining, normalize

from pydantic import BaseModel, ConfigDict, Field, field_validator

ROLES = ("user", "assistant", "system")

# id de session « sûr » pour un nom de fichier (uuid, tirets) : repris tel
# quel ; sinon haché en uuid5 déterministe (même session -> même fichier).
_MOTIF_ID_SUR = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MOTIF_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def maintenant() -> datetime:
    return datetime.now(UTC)


def normaliser(texte: str) -> str:
    """Minuscules + accents pliés (NFKD, sans diacritiques) : base de la
    recherche par mots-clés insensible à la casse et aux accents."""
    plie = normalize("NFKD", texte)
    return "".join(c for c in plie if not combining(c)).lower()


def identifiant_session(session_id: str) -> str:
    """Identifiant de fichier déterministe pour une session.

    Un uuid est repris tel quel (spec : session-<uuid>.jsonl) ; un id sûr
    court aussi repris tel quel ; tout le reste est haché en uuid5 — la
    même session retombe toujours sur le même fichier, sans caractère
    dangereux pour le système de fichiers.
    """
    if _MOTIF_UUID.fullmatch(session_id):
        return session_id
    if _MOTIF_ID_SUR.fullmatch(session_id):
        return session_id
    return str(uuid.uuid5(uuid.NAMESPACE_URL, session_id))


class Evenement(BaseModel):
    """Une ligne d'archive JSONL : {ts, session_id, device_id, role,
    content, meta} — champs exacts de la spec C3."""

    model_config = ConfigDict(extra="allow")

    ts: datetime = Field(default_factory=maintenant)
    session_id: str = Field(min_length=1)
    device_id: str = ""
    role: str
    content: str = ""
    meta: dict = Field(default_factory=dict)

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError(f"role invalide : {v!r} (valides : {', '.join(ROLES)})")
        return v

    def ligne(self) -> str:
        """Sérialisation JSONL (une ligne, sans le \\n final)."""
        return self.model_dump_json()


class Fait(BaseModel):
    """Un fait de contexte retenu (table `faits` de la base SQLite)."""

    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    kind: str = "fait"  # preference | fait | decision (libre)
    content: str = Field(min_length=1)
    source_session: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
