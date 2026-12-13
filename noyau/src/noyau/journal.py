"""Journal structuré du noyau : une ligne JSON par événement, sur stdout.

Événements émis : `requete_recue`, `decision`, `fournisseur_choisi`,
`panne_fournisseur`, `confirmation_demandee`, `confirmation_acceptee`,
`confirmation_refusee`, `confirmation_expiree`, `requete_terminee`
(decision, fournisseur final, statut, latence). C'est sur ces lignes que
se fera le retour d'expérience du routeur (arbitrage Qwen3 4B vs autre).

Bibliothèque : stdlib `logging` uniquement, formatteur maison (message =
JSON), pas de dépendance supplémentaire.
"""

import json
import logging
import sys
from datetime import UTC, datetime

LOGGER_NOM = "noyau"


def _logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NOM)


def configurer(sortie=sys.stdout) -> None:
    """Branche le journal du noyau sur stdout en JSON (idempotent)."""
    logger = _logger()
    logger.setLevel(logging.INFO)
    if not any(getattr(h, "_noyau_json", False) for h in logger.handlers):
        handler = logging.StreamHandler(sortie)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._noyau_json = True  # marqueur : déjà configuré
        logger.addHandler(handler)


def evenement(nom: str, **champs) -> None:
    """Émet une ligne JSON : {"evenement": nom, "ts": ISO 8601 UTC, ...}."""
    ligne = {"evenement": nom, "ts": datetime.now(UTC).isoformat()}
    ligne.update(champs)
    _logger().info(json.dumps(ligne, ensure_ascii=False, default=str))
