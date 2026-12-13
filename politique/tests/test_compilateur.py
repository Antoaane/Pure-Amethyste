"""Compilateur dual : chaque type de règle produit la garde ou le prompt
attendu — jamais l'inverse (critère d'acceptation C2)."""

from conftest import POLITIQUE_BASE, ecrire_politique

from politique import charger_politique, compiler
from politique.gardes import (
    Garde,
    GardeAutoriserFournisseurs,
    GardeBloquerDestination,
    GardeExigerConfirmation,
    GardeFournisseurForce,
    GardePriveUniquement,
)


def compilee(tmp_path, contenu=POLITIQUE_BASE):
    return compiler(charger_politique(ecrire_politique(tmp_path, contenu)))


def test_strict_produit_des_gardes_du_code(tmp_path):
    """Une règle strict produit un objet Garde (du code), jamais un prompt."""
    c = compilee(tmp_path)
    assert len(c.gardes) == 4  # secrets-prive, depenses-c3, jamais-internet, force-tensorx
    assert all(isinstance(g, Garde) for g in c.gardes)
    for garde in c.gardes:
        assert not any(p.extrait.regle_id == garde.regle_id for p in c.prompts)


def test_jugement_produit_des_prompts_du_texte(tmp_path):
    """Une règle jugement produit un extrait de prompt avec sévérité,
    jamais une garde."""
    c = compilee(tmp_path)
    assert [p.extrait.regle_id for p in c.prompts] == ["ton-sante", "ton-neutre"]
    assert {p.extrait.severite for p in c.prompts} == {"haute", "basse"}
    for prompt in c.prompts:
        assert not any(g.regle_id == prompt.extrait.regle_id for g in c.gardes)
        assert prompt.extrait.texte  # du texte, jamais un objet garde


def test_chaque_type_de_garde(tmp_path):
    c = compilee(tmp_path)
    par_id = {g.regle_id: g for g in c.gardes}
    assert isinstance(par_id["secrets-prive"], GardePriveUniquement)
    assert isinstance(par_id["depenses-c3"], GardeExigerConfirmation)
    assert par_id["depenses-c3"].niveau_min == "C3"
    assert isinstance(par_id["force-tensorx"], GardeFournisseurForce)
    assert par_id["force-tensorx"].fournisseur == "tensorx"
    assert isinstance(par_id["jamais-internet"], GardeBloquerDestination)
    assert par_id["jamais-internet"].destinations == ["internet"]


def test_liste_blanche_compilee(tmp_path):
    contenu = POLITIQUE_BASE.replace(
        "garde: {type: prive_uniquement}",
        "garde: {type: autoriser_fournisseurs, fournisseurs: [ollama, tensorx]}",
        1,
    )
    c = compilee(tmp_path, contenu)
    garde = {g.regle_id: g for g in c.gardes}["secrets-prive"]
    assert isinstance(garde, GardeAutoriserFournisseurs)
    assert garde.fournisseurs == ["ollama", "tensorx"]


def test_les_gardes_ne_portent_jamais_de_texte_de_prompt(tmp_path):
    """Invariant structurel : une garde ne contient aucun champ prompt —
    le compilateur ne possède pas de chemin strict -> prompt."""
    c = compilee(tmp_path)
    for garde in c.gardes:
        assert not getattr(garde, "prompt", None)
