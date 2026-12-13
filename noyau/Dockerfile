# Image du service noyau (chantier C1/C1.bis).
# Installation éditable : le paquet `noyau` est importé depuis /app/src,
# ce qui garde le chemin par défaut de la config valide (/app/config/config.yaml).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY config/ ./config/

RUN pip install --no-cache-dir -e .

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "noyau.api:app", "--host", "0.0.0.0", "--port", "8000"]
