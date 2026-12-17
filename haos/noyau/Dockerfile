# Add-on HAOS « Pure-Améthyste Noyau ».
# PAS DE BUILD PARALLÈLE : la source est le dépôt GitHub lui-même (la
# même que docker-compose), cloné au tag chantier/* indiqué.
#
# ARG VERSION :
# - défaut = le tag du chantier le plus récent au moment de la mise à
#   jour de cet add-on — le supervisor HAOS construit sans --build-arg,
#   mettre à jour cette valeur à chaque fusion de chantier ;
# - surcharge manuelle possible (tag OU branche) :
#     docker build --build-arg VERSION=chantier/c3bis haos/noyau
# - prérequis : le tag doit exister sur origin (fusionner le chantier
#   et poser son tag AVANT d'installer cet add-on).
ARG VERSION=chantier/c35bis

FROM alpine/git:latest AS source
ARG VERSION
RUN git clone --depth 1 --branch "${VERSION}" \
    https://github.com/Antoaane/Pure-Amethyste.git /depot

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Mêmes étapes que noyau/Dockerfile (docker-compose) — les faire évoluer
# ensemble : toute divergence est un build parallèle interdit.
COPY --from=source /depot/noyau/pyproject.toml /depot/noyau/README.md ./noyau/
COPY --from=source /depot/noyau/src/ ./noyau/src/
COPY --from=source /depot/noyau/config/ ./noyau/config/

RUN pip install --no-cache-dir -e ./noyau

COPY --from=source /depot/politique/pyproject.toml ./politique/
COPY --from=source /depot/politique/src/ ./politique/src/
COPY --from=source /depot/politique/regles/ ./politique/regles/

RUN pip install --no-cache-dir -e ./politique

COPY --from=source /depot/memoire/pyproject.toml ./memoire/
COPY --from=source /depot/memoire/src/ ./memoire/src/

RUN pip install --no-cache-dir -e ./memoire

COPY run.sh /run.sh
RUN chmod +x /run.sh

EXPOSE 8000

# le supervisor exécute l'entrypoint : run.sh projette les options vers
# les variables existantes du dépôt, patche la config, lance uvicorn.
ENTRYPOINT ["/run.sh"]
