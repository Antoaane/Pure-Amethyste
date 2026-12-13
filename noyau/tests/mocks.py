"""Fournisseurs mockés pour les tests unitaires."""

from collections.abc import AsyncIterator
from types import ModuleType, SimpleNamespace


def creer_litellm_espion(morceaux: tuple[str, ...] = ("ok",)) -> ModuleType:
    """Faux module litellm : enregistre chaque appel `acompletion(**kwargs)`
    et renvoie un flux de chunks OpenAI. Le champ `module.appels` liste les
    kwargs reçus (modèle, messages, extra_body...) — provider espion C1.bis."""
    appels: list[dict] = []

    async def acompletion(**kwargs):
        appels.append(kwargs)

        async def flux():
            for m in morceaux:
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=m))]
                )

        return flux()

    module = ModuleType("litellm")
    module.acompletion = acompletion
    module.appels = appels
    return module


class ProviderMock:
    def __init__(self, nom: str, morceaux: list[str] | None = None) -> None:
        self.nom = nom
        self.morceaux = morceaux or [f"[{nom}] réponse "]
        self.appels: list[str] = []

    async def stream(self, text: str, contexte: dict) -> AsyncIterator[str]:
        self.appels.append(text)
        for m in self.morceaux:
            yield m


class ProviderPanne:
    """Fournisseur qui échoue systématiquement (erreur, quota, crédit)."""

    def __init__(self, nom: str, message: str = "quota dépassé") -> None:
        self.nom = nom
        self.message = message
        self.appels = 0

    async def stream(self, text: str, contexte: dict) -> AsyncIterator[str]:
        self.appels += 1
        from noyau.providers import ProviderError

        raise ProviderError(f"{self.nom}: {self.message}")
        yield ""  # pragma: no cover


class ProviderPanneApresDebut:
    """Fournisseur qui stream un morceau puis échoue (pancute en cours)."""

    def __init__(self, nom: str) -> None:
        self.nom = nom
        self.appels = 0

    async def stream(self, text: str, contexte: dict) -> AsyncIterator[str]:
        from noyau.providers import ProviderError

        self.appels += 1
        yield f"[{self.nom}] début "
        raise ProviderError(f"{self.nom}: coupure en cours de streaming")
