# Pure-Améthyste — dépôt d'add-ons Home Assistant OS

Deux add-ons locaux pour tester l'infra (noyau + politique + mémoire)
sur le NUC sous HAOS, avant le chantier C4 (vocal) :

| Dossier | Add-on | Rôle |
|---|---|---|
| `ollama/` | Pure-Améthyste Ollama | serveur d'inférence local (image officielle `ollama/ollama`), modèle `qwen3:4b` tiré au premier démarrage, port 11434 **interne** |
| `noyau/` | Pure-Améthyste Noyau | le dépôt GitHub cloné au tag `chantier/*` (ARG `VERSION`), uvicorn sur le port 8000 |

Stratégie : `docs/haos.md` (installation de zéro) et la section
« Packaging Home Assistant OS » de `docs/deploiement.md` — jamais de
build parallèle : l'add-on noyau construit depuis LA source du dépôt,
la même que docker-compose.

Installation en résumé : copier le contenu de ce dossier dans le
partage `/addons` de HAOS (Samba ou SSH) → dépôt local dans la boutique
→ installer **Ollama d'abord** (attendre le téléchargement du modèle),
puis **Noyau**. Port 8000 : réseau local / Tailscale uniquement,
**jamais exposé sur Internet** (barrière d'auth en C6).
