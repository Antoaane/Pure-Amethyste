# Pure-Améthyste — point d'entrée unique des commandes du dépôt.
#
# Aujourd'hui les cibles délèguent au seul service existant (noyau) ;
# chaque nouveau service (C3 mémoire, C4 vocal, C7 notes) étendra les
# cibles lint/test avec sa propre ligne.

# Interpréteur Python du noyau : venv local s'il existe, sinon le python du PATH.
NOYAU_PY := $(shell if [ -x noyau/.venv/bin/python ]; then echo noyau/.venv/bin/python; elif [ -x noyau/.venv/Scripts/python.exe ]; then echo noyau/.venv/Scripts/python.exe; else echo python; fi)

.PHONY: help lint test up down

help: ## Affiche les cibles disponibles
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-8s\033[0m %s\n", $$1, $$2}'

lint: ## Lint (ruff) — aujourd'hui : noyau
	cd noyau && $(NOYAU_PY) -m ruff check .

test: ## Tests (pytest) — aujourd'hui : noyau
	cd noyau && $(NOYAU_PY) -m pytest -q

up: ## Build et démarre tous les services (docker compose, détaché)
	docker compose up -d --build

down: ## Arrête tous les services
	docker compose down
