# Noyau Pure-Améthyste (C1)

Service de routing et de fallbacks : reçoit une requête textuelle avec son
contexte, la fait évaluer par le moteur de politique, route vers le bon
fournisseur selon la matrice d'inférence, gère la chaîne de fallbacks avec
confirmation à chaque bascule, et répond en streaming SSE.

## Endpoints

- `POST /v1/requests` — corps `{session_id, device_id, text, locale, contexte?}`,
  réponse Server-Sent Events : `token`, `pending_confirmation`, `done`, `error`.
- `POST /v1/confirmations/{id}` — corps `{accepte: bool}` : tranche une
  confirmation en attente (bascule de fallback ou action).
- `GET /v1/confirmations` — liste des confirmations en attente.
- `GET /healthz` — santé du noyau.
- `GET`/`PUT /v1/config/routing` — modèle Ollama et `keep_alive` configurables
  à chaud (effet à la requête suivante, sans redémarrage).

## Événement `pending_confirmation`

```json
{"id": "...", "type": "pending_confirmation", "confirmation_type": "fallback_bascule",
 "payload": {"depuis": "tensorx", "vers": "mistral", "raison": "...", "session_id": "..."}}
```

Le fournisseur suivant n'est jamais appelé sans confirmation (`accepte: true`).
Un refus ou un délai expiré termine la requête avec un événement `error`
(`fallback_refuse` / `confirmation_timeout`). Jamais de bascule silencieuse.

## Lancer

```bash
cd noyau
pip install -e ".[dev]"
uvicorn noyau.api:app --host 0.0.0.0 --port 8000
```

Configuration : `config/config.yaml` (matrice d'inférence, chaîne de fallback,
modèles, `keep_alive`). Clés d'API via variables d'environnement
(`TENSORX_API_KEY`, `MISTRAL_API_KEY`).

## Client de test

```bash
python scripts/test_sse_client.py --texte "résume ce document" --auto-confirme
```

## Tests

```bash
pytest                      # unitaires, fournisseurs mockés
pytest -m integration       # nécessite un Ollama local (OLLAMA_BASE_URL, OLLAMA_MODEL)
```
