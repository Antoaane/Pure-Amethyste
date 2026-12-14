# Pure-Améthyste — point d'entrée unique des commandes du dépôt.
#
# Chaque service étend les cibles lint/test avec sa propre ligne :
# aujourd'hui le noyau (C1) et la politique (C2, paquet + module monté
# dans le noyau). Les services futurs (C3 mémoire, C4 vocal, C7 notes)
# suivront le même schéma.

# Interpréteurs Python : venv local du service s'il existe, sinon le
# venv du noyau (ils partagent les dépendances), sinon le python du PATH.
NOYAU_PY := $(shell if [ -x noyau/.venv/bin/python ]; then echo noyau/.venv/bin/python; elif [ -x noyau/.venv/Scripts/python.exe ]; then echo noyau/.venv/Scripts/python.exe; else echo python; fi)
POLITIQUE_PY := $(shell if [ -x politique/.venv/bin/python ]; then echo politique/.venv/bin/python; elif [ -x politique/.venv/Scripts/python.exe ]; then echo politique/.venv/Scripts/python.exe; else echo $(NOYAU_PY); fi)
MEMOIRE_PY := $(shell if [ -x memoire/.venv/bin/python ]; then echo memoire/.venv/bin/python; elif [ -x memoire/.venv/Scripts/python.exe ]; then echo memoire/.venv/Scripts/python.exe; else echo $(NOYAU_PY); fi)

.PHONY: help lint test up down

help: ## Affiche les cibles disponibles
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-8s\033[0m %s\n", $$1, $$2}'

lint: ## Lint (ruff) — noyau + politique + memoire
	cd noyau && $(NOYAU_PY) -m ruff check .
	cd politique && $(POLITIQUE_PY) -m ruff check .
	cd memoire && $(MEMOIRE_PY) -m ruff check .

test: ## Tests (pytest) — noyau + politique + memoire
	cd noyau && $(NOYAU_PY) -m pytest -q
	cd politique && $(POLITIQUE_PY) -m pytest -q
	cd memoire && $(MEMOIRE_PY) -m pytest -q

up: ## Build et démarre tous les services (docker compose, détaché)
	docker compose up -d --build

down: ## Arrête tous les services
	docker compose down
