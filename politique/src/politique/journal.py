"""Journal structuré du module politique : une ligne JSON par événement, sur stdout.

Convention du dépôt (docs/journalisation.md) : stdlib `logging` uniquement,
formatteur maison (message = JSON), pas de dépendance supplémentaire.

Événements : `politique_chargee`, `action_creee`, `action_confirmee`,
`action_refusee`, `action_expiree`. L'expiration reste silencieuse pour
l'utilisateur : cet événement n'est qu'une trace d'exploitation, aucune
notification n'est émise, l'action n'est jamais exécutée.
"""

import json
import logging
import sys
from datetime import UTC, datetime

LOGGER_NOM = "politique"


def _logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NOM)


def configurer(sortie=sys.stdout) -> None:
    """Branche le journal de la politique sur stdout en JSON (idempotent)."""
    logger = _logger()
    logger.setLevel(logging.INFO)
    if not any(getattr(h, "_politique_json", False) for h in logger.handlers):
        handler = logging.StreamHandler(sortie)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._politique_json = True  # marqueur : déjà configuré
        logger.addHandler(handler)


def evenement(nom: str, **champs) -> None:
    """Émet une ligne JSON : {"evenement": nom, "ts": ISO 8601 UTC, ...}."""
    ligne = {"evenement": nom, "ts": datetime.now(UTC).isoformat()}
    ligne.update(champs)
    _logger().info(json.dumps(ligne, ensure_ascii=False, default=str))
