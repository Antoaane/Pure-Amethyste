"""Erreur de politique : YAML illisible, schéma invalide, fusion impossible.

Le validateur agrège TOUS les problèmes rencontrés (un par ligne, avec le
fichier source) avant d'échouer : corriger une politique invalide ne doit
pas nécessiter dix démarrages successifs.
"""


class ErreurPolitique(Exception):
    """Échec de chargement ou de validation de la politique.

    Levée au démarrage : le service ne démarre pas tant que la politique
    n'est pas valide (contrainte du chantier C2). Le message liste chaque
    problème avec son fichier.
    """

    def __init__(self, problemes: list[str]) -> None:
        self.problemes = list(problemes)
        details = "\n- ".join(self.problemes)
        super().__init__(f"Politique invalide ({len(self.problemes)} problème(s)) :\n- {details}")
