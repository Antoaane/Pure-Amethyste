#!/usr/bin/env bash
# Add-on Pure-Améthyste Noyau.
#
# 1. Projette les options du supervisor (/data/options.json) vers les
#    variables d'environnement EXISTANTES du dépôt — jamais de nouvelle
#    variable, jamais de secret en dur ;
# 2. crée le layout data/ persistant canonique (history, context,
#    notes, index) dans le partage /share de HAOS ;
# 3. patche la config du noyau (modèle, keep_alive, adresse Ollama) ;
# 4. lance uvicorn (port 8000).
set -e

python3 - <<'PY' > /tmp/env.sh
import json
import shlex

try:
    with open("/data/options.json") as fichier:
        options = json.load(fichier)
except FileNotFoundError:
    options = {}

def exporter(nom, defaut=None):
    valeur = options.get(nom, defaut)
    if valeur is None or valeur == "":
        return
    if isinstance(valeur, bool):
        valeur = "true" if valeur else "false"
    print(f"export {nom}={shlex.quote(str(valeur))}")

# Variables EXISTANTES uniquement (.env.example, docs/memoire.md) :
# rien d'inventé ici, les clés d'options portent leur nom.
exporter("TENSORX_API_KEY")
exporter("MISTRAL_API_KEY")
exporter("PA_POLITIQUE_REGLES", "/app/politique/regles")
exporter("PA_MEMOIRE_DATA", "/share/pure-amethyste")
PY
set -a; . /tmp/env.sh; set +a; rm -f /tmp/env.sh

# Layout canonique persistant (docs/deploiement.md) — /share est le
# partage HAOS accessible par Samba, jamais synchronisé vers un cloud.
mkdir -p "${PA_MEMOIRE_DATA:-/share/pure-amethyste}"/{history,context,notes,index}

# Patch de la config du noyau : modèle, keep_alive, adresse Ollama.
# Le config.yaml du dépôt garde ses défauts pour docker-compose ; sous
# HAOS, ces trois valeurs viennent des options de l'add-on.
python3 - <<'PY'
import json

import yaml

try:
    with open("/data/options.json") as fichier:
        options = json.load(fichier)
except FileNotFoundError:
    options = {}

chemin = "/app/noyau/config/config.yaml"
with open(chemin, encoding="utf-8") as fichier:
    config = yaml.safe_load(fichier) or {}

ollama = config.setdefault("routeur", {}).setdefault("ollama", {})
ollama["model"] = options.get("model", "qwen3:4b")   # tag ollama réel (qwen3:4b)
ollama["keep_alive"] = options.get("keep_alive", "-1")  # -1 : jamais déchargé
ollama["base_url"] = options.get("ollama_base_url", "http://local-ollama:11434/v1")

with open(chemin, "w", encoding="utf-8") as fichier:
    yaml.safe_dump(config, fichier, allow_unicode=True, sort_keys=False)
PY

echo "[pure-amethyste-noyau] démarrage — API sur le port 8000 (LAN/Tailscale uniquement)"
python3 -m uvicorn noyau.api:app --host 0.0.0.0 --port 8000 &
UVICORN=$!

# REX NUC : le supervisor exigeait un arrêt propre (exit 143 sinon) —
# SIGTERM -> uvicorn s'arrête gracieusement (requêtes en cours
# terminées), puis exit 0.
arret_propre() {
    echo "[pure-amethyste-noyau] SIGTERM : arrêt propre…"
    kill -TERM "$UVICORN" 2>/dev/null || true
    wait "$UVICORN" 2>/dev/null || true
    exit 0
}
trap arret_propre TERM INT

wait "$UVICORN"
exit $?
