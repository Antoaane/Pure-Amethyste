"""Compilateur dual de la politique (C2).

- règles `strict`   -> objets `Garde` : du code Python, exécuté
  mécaniquement par le routeur avant tout appel de modèle ;
- règles `jugement` -> `PromptExtrait` : du texte injecté dans le prompt
  système des acteurs, avec sévérité paramétrable.

Contrainte non négociable : une règle strict ne produit JAMAIS un prompt
et une règle jugement ne produit JAMAIS une garde. Les deux listes sont
remplies par des chemins disjoints (`compiler_garde` ne sait produire
que des gardes ; aucun chemin du compilateur n'écrit dans `prompts`
autrement qu'à partir d'une `RegleJugement`).
"""

import re
from dataclasses import dataclass, field

from .decision import PromptExtrait
from .gardes import Garde, compiler_garde
from .schema import Conditions, ConfigAction, RegleJugement, RegleStrict
from .validateur import Politique


@dataclass
class MotifCompile:
    """Motif regex compilé (insensible à la casse) -> niveau + doute."""

    pattern: re.Pattern[str]
    niveau: str
    doute: bool


@dataclass
class PromptCompile:
    """Règle jugement compilée : conditions d'injection + extrait."""

    conditions: Conditions
    extrait: PromptExtrait


@dataclass
class PolitiqueCompilee:
    """Politique prête à l'exécution : tout est compilé, rien n'est relu
    du YAML à chaud."""

    motifs: dict[str, list[MotifCompile]] = field(default_factory=dict)
    defauts: dict[str, str] = field(default_factory=dict)
    destinations: dict[str, str] = field(default_factory=dict)
    actions: dict[str, ConfigAction] = field(default_factory=dict)
    ttl_defaut_s: int = 120
    confirmation_defaut: str = "C0"
    confirmation_table: list[tuple[Conditions, str]] = field(default_factory=list)
    gardes: list[Garde] = field(default_factory=list)
    prompts: list[PromptCompile] = field(default_factory=list)


def compiler(politique: Politique) -> PolitiqueCompilee:
    """Compile la politique validée. Ne peut pas échouer silencieusement :
    la validation a déjà rejeté tout YAML ambigu."""
    motifs: dict[str, list[MotifCompile]] = {}
    defauts: dict[str, str] = {}
    for axe, config in politique.axes.items():
        motifs[axe] = [
            MotifCompile(pattern=re.compile(motif, re.IGNORECASE), niveau=regle.niveau, doute=regle.doute)
            for regle in config.regles
            for motif in regle.motifs
        ]
        defauts[axe] = config.defaut

    gardes: list[Garde] = []
    prompts: list[PromptCompile] = []
    for regle in politique.regles:
        if isinstance(regle, RegleStrict):
            # chemin strict -> garde, exclusivement.
            gardes.append(compiler_garde(regle))
        elif isinstance(regle, RegleJugement):
            # chemin jugement -> prompt, exclusivement.
            prompts.append(
                PromptCompile(
                    conditions=regle.quand,
                    extrait=PromptExtrait(
                        regle_id=regle.id,
                        severite=regle.severite,
                        texte=regle.prompt,
                    ),
                )
            )
        else:  # défensif : union discriminée déjà validée par le schéma
            raise TypeError(f"type de règle inconnu : {type(regle).__name__}")

    return PolitiqueCompilee(
        motifs=motifs,
        defauts=defauts,
        destinations=dict(politique.destinations),
        actions=dict(politique.actions.types),
        ttl_defaut_s=politique.actions.ttl_defaut_s,
        confirmation_defaut=politique.confirmation.defaut,
        confirmation_table=[(entree.quand, entree.niveau) for entree in politique.confirmation.table],
        gardes=gardes,
        prompts=prompts,
    )
