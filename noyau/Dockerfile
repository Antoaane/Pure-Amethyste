# Image du service noyau (C1/C1.bis) avec le moteur de politique C2.
# ⚠️ Contexte de build = racine du dépôt (docker-compose: context: .,
# dockerfile: noyau/Dockerfile) : l'image installe les deux paquets.
#
# Installations éditables :
# - le paquet `noyau` est importé depuis /app/noyau/src, ce qui garde le
#   chemin par défaut de la config valide (/app/noyau/config/config.yaml) ;
# - le paquet `politique` est importé depuis /app/politique/src, avec ses
#   règles YAML versionnées dans /app/politique/regles (montage compose en
#   lecture seule : éditer les règles sans rebuild).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY noyau/pyproject.toml noyau/README.md ./noyau/
COPY noyau/src/ ./noyau/src/
COPY noyau/config/ ./noyau/config/

RUN pip install --no-cache-dir -e ./noyau

COPY politique/pyproject.toml ./politique/
COPY politique/src/ ./politique/src/
COPY politique/regles/ ./politique/regles/

RUN pip install --no-cache-dir -e ./politique

# Mémoire (C3) : paquet `memoire`, données dans /app/data (bind mount compose)
COPY memoire/pyproject.toml ./memoire/
COPY memoire/src/ ./memoire/src/

RUN pip install --no-cache-dir -e ./memoire

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "noyau.api:app", "--host", "0.0.0.0", "--port", "8000"]
