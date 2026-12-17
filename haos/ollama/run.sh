#!/usr/bin/env bash
# Add-on Pure-Améthyste Ollama : démarre le serveur (port interne 11434)
# puis tire le modèle au premier démarrage. Les modèles sont persistés
# dans le partage /share de HAOS : le pull n'a lieu qu'une fois, même
# après mise à jour de l'add-on.
set -e

# options du supervisor (valeur par défaut : qwen3:4b)
MODEL="qwen3:4b"
if [ -f /data/options.json ]; then
    LU="$(sed -n 's/.*"model"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        /data/options.json | head -n 1)"
    [ -n "$LU" ] && MODEL="$LU"
fi

mkdir -p "${OLLAMA_MODELS:-/share/pure-amethyste/ollama}"

ollama serve &
SERVEUR=$!
trap 'kill "$SERVEUR" 2>/dev/null || true' TERM INT

# attendre l'API : le CLI échoue tant que le serveur ne répond pas
until ollama list >/dev/null 2>&1; do
    sleep 1
done

# premier démarrage seulement (modèles persistés)
if ! ollama list | awk '{print $1}' | grep -qxF "$MODEL"; then
    echo "[pure-amethyste-ollama] premier démarrage : récupération de ${MODEL} (plusieurs minutes)…"
    ollama pull "$MODEL"
fi

# warm-up : premier passage du modèle en RAM dès le démarrage — latence
# constante à la première requête. Le OLLAMA_KEEP_ALIVE=-1 du serveur le
# garde ensuite en mémoire jusqu'à l'arrêt de l'add-on.
echo "[pure-amethyste-ollama] préchargement de ${MODEL}…"
echo "" | ollama run "$MODEL" >/dev/null

echo "[pure-amethyste-ollama] prêt : ${MODEL} en RAM — port interne 11434"
wait "$SERVEUR"
