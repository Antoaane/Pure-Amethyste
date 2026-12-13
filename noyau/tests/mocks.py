"""Fournisseurs mockés pour les tests unitaires."""

from typing import AsyncIterator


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
