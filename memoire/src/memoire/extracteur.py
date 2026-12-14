"""Extraction déterministe de faits (chantier C3.bis).

Détection en français des formulations EXPLICITES de mémorisation
(« retiens que… », « souviens-toi que… », « note que… », « je préfère… »,
« j'aime… ») : heuristique regex, aucune inférence de modèle, aucun
fait implicite (post-MVP).

Règles :
- la PREMIÈRE formulation qui matche gagne (ordre de la config) ;
- contenu du fait = texte APRÈS le motif, espaces et ponctuation de fin
  retirés, plafonné à 500 caractères ;
- kind = celui de la formulation, forcé « preference » si le contenu
  contient « je préfère » / « je prefere » / « j'aime » / « j'adore » ;
- motif sans contenu exploitable -> aucun fait.

Les formulations ({motif, kind}) sont passées en argument : elles vivent
dans la config du noyau (section `memoire.formulation`), jamais en dur
ici. Le fait extrait ne va nulle part d'autre que la base locale — il
suit la route politique de la requête, jamais un fournisseur de plus.
"""

import re

TAILLE_MAX_CONTENU = 500
PONCTUATION_FIN = " .,;:!?"
MARQUEURS_PREFERENCE = ("je préfère", "je prefere", "j'aime", "j'adore")


def extraire_fait(texte: str, formulations: list[dict]) -> dict | None:
    """Extrait un fait d'une formulation explicite — ou None.

    Retourne {"content": str, "kind": str} ; la session source reste à
    la charge de l'appelant (le routeur la connaît).
    """
    if not texte:
        return None
    for entree in formulations:
        motif = str(entree.get("motif", ""))
        if not motif:
            continue
        correspondance = re.search(re.escape(motif), texte, re.IGNORECASE)
        if correspondance is None:
            continue
        contenu = texte[correspondance.end():].strip()
        contenu = contenu.strip(PONCTUATION_FIN).strip()
        if not contenu:
            continue  # « retiens que … » sans rien à retenir
        if len(contenu) > TAILLE_MAX_CONTENU:
            contenu = contenu[:TAILLE_MAX_CONTENU].rstrip()
        kind = str(entree.get("kind", "fait"))
        if any(marqueur in contenu.lower() for marqueur in MARQUEURS_PREFERENCE):
            kind = "preference"
        return {"content": contenu, "kind": kind}
    return None
