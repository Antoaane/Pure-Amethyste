# Add-on HAOS « Pure-Améthyste Ollama ».
# Image officielle ollama/ollama — aucun build parallèle : le serveur
# d'inférence est celui d'en haut ; cet add-on n'ajoute que l'entrypoint
# run.sh (serve + pull du modèle au premier démarrage) et le dossier des
# modèles, persisté dans le partage /share de HAOS.
#
# Pin de version : surcharger par --build-arg OLLAMA_VERSION=<tag>
# (le supervisor HAOS construit sans --build-arg : mettre à jour cette
# valeur pour épingler une nouvelle version).
ARG OLLAMA_VERSION=0.40.22
FROM ollama/ollama:${OLLAMA_VERSION}

COPY run.sh /run.sh
RUN chmod +x /run.sh

# Le supervisor HAOS exécute l'entrypoint de l'image : run.sh prend le
# relais de l'entrypoint officiel (/bin/ollama serve) pour gérer le
# premier démarrage.
ENTRYPOINT ["/run.sh"]
