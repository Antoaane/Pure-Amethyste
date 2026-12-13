"""Intégration du vrai moteur de politique C2 (paquet `politique`) dans le
noyau : décision projetée dans le contrat C1, démarrage impossible sur
YAML invalide, endpoints /v1/pending montés dans l'API."""

import httpx
import pytest

pytest.importorskip("politique", reason="paquet C2 non installé — noyau en mode factice")

from mocks import ProviderMock

from noyau.api import creer_app
from noyau.config import Config, ConfigFournisseur
from noyau.politique import MoteurPolitiqueReelle, Requete, moteur_depuis_mode

POLITIQUE_MINIMALE = """
version: 1
fournisseurs: [ollama, tensorx, mistral]
destinations:
  local: T0
  internet: T3
axes:
  donnee:
    regles:
      - motifs: ["mot de passe"]
        niveau: D3
      - motifs: ["santé"]
        niveau: D2
        doute: true
    defaut: D1
  action:
    regles:
      - motifs: ["achète"]
        niveau: A3
    defaut: A0
  destination:
    regles: []
    defaut: T0
actions:
  ttl_defaut_s: 120
  types:
    note:
      redactionnel: true
      niveau_action: A1
      destination: local
confirmation:
  table:
    - quand: {donnee_min: D2}
      niveau: C2
  defaut: C0
regles:
  - id: secrets-prive
    type: strict
    quand: {donnee_min: D3}
    garde: {type: prive_uniquement}
  - id: force-tensorx
    type: strict
    quand: {donnee: D3}
    garde: {type: fournisseur_force, fournisseur: tensorx}
"""

FOURNISSEURS_NOYAU = ["ollama", "tensorx", "mistral"]


def ecrire(tmp_path, contenu: str):
    chemin = tmp_path / "politique.yaml"
    chemin.write_text(contenu, encoding="utf-8")
    return str(chemin)


def config_test(mode: str = "politique", regles: str | None = None) -> Config:
    return Config(
        matrice={"regles": [], "defaut": "ollama"},
        chaine_fallback=["tensorx", "mistral", "ollama"],
        fournisseurs={n: ConfigFournisseur(nom=n, prive_seulement=(n != "mistral"))
                     for n in FOURNISSEURS_NOYAU},
        politique_mode=mode,
        politique_regles=regles,
    )


def test_mode_politique_construit_l_adaptateur(tmp_path):
    moteur = moteur_depuis_mode(
        "politique",
        chemin_regles=ecrire(tmp_path, POLITIQUE_MINIMALE),
        fournisseurs_connus=FOURNISSEURS_NOYAU,
    )
    assert isinstance(moteur, MoteurPolitiqueReelle)
    assert moteur.magasin_actions is not None


def test_decision_c2_projetee_dans_le_contrat_du_noyau(tmp_path):
    """La décision C2 remplit la Decision du noyau : axes, confirmation,
    garde fournisseur_force, règles déclenchées."""
    moteur = moteur_depuis_mode(
        "politique",
        chemin_regles=ecrire(tmp_path, POLITIQUE_MINIMALE),
        fournisseurs_connus=FOURNISSEURS_NOYAU,
    )
    decision = moteur.requete_vers_decision(
        Requete(session_id="s1", device_id="d1", text="montre-moi mon mot de passe"), {}
    )
    assert decision.donnee == "D3"
    assert decision.sensible
    assert decision.fournisseur_force == "tensorx"
    assert decision.regle == "secrets-prive,force-tensorx"
    # une requête anodine : rien de forcé
    decision = moteur.requete_vers_decision(
        Requete(session_id="s1", device_id="d1", text="bonjour"), {}
    )
    assert not decision.sensible
    assert decision.fournisseur_force is None


def test_doute_c2_routage_prive_dans_le_routeur(tmp_path):
    """Au doute (règle marquée doute) : sensible=True -> le routeur ne
    propose que des fournisseurs privés (jamais de refus)."""
    from noyau.confirmations import GestionnaireConfirmations
    from noyau.router import Routeur

    moteur = moteur_depuis_mode(
        "politique",
        chemin_regles=ecrire(tmp_path, POLITIQUE_MINIMALE),
        fournisseurs_connus=FOURNISSEURS_NOYAU,
    )
    config = config_test(regles=ecrire(tmp_path, POLITIQUE_MINIMALE))
    routeur = Routeur(
        config,
        {n: ProviderMock(nom=n) for n in FOURNISSEURS_NOYAU},
        moteur,
        GestionnaireConfirmations(2),
    )
    decision = moteur.requete_vers_decision(
        Requete(session_id="s1", device_id="d1", text="quelle est ma situation santé ?"), {}
    )
    assert decision.sensible  # doute -> privé
    sequence = routeur.sequence("mistral", decision)
    assert "mistral" not in sequence  # cloud public exclu d'une requête sensible
    assert sequence  # jamais de refus : il reste des fournisseurs privés


def test_fournisseur_force_inconnu_du_noyau_arrete_le_demarrage(tmp_path):
    """Fournisseur valide pour la politique mais absent du noyau :
    erreur mécanique au démarrage (fail fast), pas de routage au hasard."""
    contenu = POLITIQUE_MINIMALE.replace(
        "fournisseurs: [ollama, tensorx, mistral]",
        "fournisseurs: [ollama, tensorx, mistral, openai]",
    ).replace("fournisseur: tensorx}", "fournisseur: openai}")
    with pytest.raises(ValueError, match="fournisseur inconnu du noyau"):
        moteur_depuis_mode(
            "politique",
            chemin_regles=ecrire(tmp_path, contenu),
            fournisseurs_connus=FOURNISSEURS_NOYAU,
        )


def test_yaml_invalide_arrete_la_creation_de_l_app(tmp_path):
    """Spec C2 n°1 : YAML invalide = le service ne démarre pas (message
    explicite), ici à la création de l'app du noyau."""
    from politique import ErreurPolitique

    chemin = ecrire(tmp_path, POLITIQUE_MINIMALE.replace("version: 1", "version: 2"))
    with pytest.raises(ErreurPolitique) as excinfo:
        creer_app(
            config=config_test(regles=chemin),
            providers={n: ProviderMock(nom=n) for n in FOURNISSEURS_NOYAU},
        )
    assert "version" in str(excinfo.value)


async def test_endpoints_pending_montes_dans_l_api_du_noyau(tmp_path):
    """Le routeur C2 /v1/pending est monté sur le port du noyau : toutes
    les surfaces voient le même magasin."""
    chemin = ecrire(tmp_path, POLITIQUE_MINIMALE)
    app = creer_app(
        config=config_test(regles=chemin),
        providers={n: ProviderMock(nom=n) for n in FOURNISSEURS_NOYAU},
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # vide au démarrage
        reponse = await client.get("/v1/pending")
        assert reponse.status_code == 200
        assert reponse.json() == {"en_attente": []}

        # une action en attente (créée par l'orchestrateur, interne)
        magasin = app.state.actions
        action = magasin.creer("note", {"brouillon": "Bonjour Antoine"}, "C3", ["telephone"])

        # confirmée depuis une surface : validée pour toutes
        reponse = await client.post(f"/v1/pending/{action.id}/confirm", json={"surface": "telephone"})
        assert reponse.status_code == 200
        reponse = await client.get("/v1/pending")
        assert reponse.json() == {"en_attente": []}

        # les confirmations C1 du noyau restent en place
        reponse = await client.get("/v1/confirmations")
        assert reponse.status_code == 200


async def test_mode_factice_ne_monte_pas_les_endpoints_c2():
    """Sans le moteur C2 (mode factice), l'API du noyau reste inchangée."""
    from noyau.politique import PolitiqueFactice

    app = creer_app(
        config=config_test(mode="factice"),
        politique=PolitiqueFactice(),
        providers={n: ProviderMock(nom=n) for n in FOURNISSEURS_NOYAU},
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/v1/pending")).status_code == 404
