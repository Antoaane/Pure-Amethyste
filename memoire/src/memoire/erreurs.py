"""Erreurs du module mémoire (C3)."""


class ErreurMemoire(Exception):
    """Archive illisible/corrompue, export impossible, session inconnue.

    Le message nomme le fichier et la cause : le noyau peut la logger et
    continuer à servir (la mémoire ne doit jamais casser le routage).
    """


class SessionInconnue(ErreurMemoire):
    """Aucune archive pour cette session (export impossible)."""
