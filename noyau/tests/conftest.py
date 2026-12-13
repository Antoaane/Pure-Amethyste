import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from noyau.config import Config, ConfigFournisseur
from noyau.confirmations import GestionnaireConfirmations
from noyau.politique import PolitiqueFactice, Requete
from noyau.router import Routeur


def config_test() -> Config:
    """Config réaliste : ollama/tensorx privés, mistral cloud public."""
    return Config(
        matrice={
            "regles": [
                {"nom": "sensible", "quand": {"sensible": True}, "fournisseur": "tensorx"},
                {"nom": "lourd", "quand": {"sensible": False, "lourd": True, "donnee_max": "D1"},
                 "fournisseur": "mistral"},
                {"nom": "defaut", "quand": {}, "fournisseur": "ollama"},
            ],
            "defaut": "ollama",
        },
        chaine_fallback=["tensorx", "mistral", "ollama"],
        confirmation_timeout_s=2,
        fournisseurs={
            "ollama": ConfigFournisseur(nom="ollama", prive_seulement=True),
            "tensorx": ConfigFournisseur(nom="tensorx", prive_seulement=True),
            "mistral": ConfigFournisseur(nom="mistral", prive_seulement=False),
        },
    )


def routeur_test(providers, decision_fixe=None, timeout=2) -> Routeur:
    conf = config_test()
    conf.confirmation_timeout_s = timeout
    return Routeur(
        conf,
        providers,
        PolitiqueFactice(decision_fixe),
        GestionnaireConfirmations(timeout),
    )


def requete(texte="bonjour") -> Requete:
    return Requete(session_id="s1", device_id="d1", text=texte)


async def collecter(routeur, req):
    return [e async for e in routeur.traiter(req, {})]
