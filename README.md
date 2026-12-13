# Pure-Améthyste

Assistant vocal privé de type « Jarvis », auto-hébergé, sous le contrôle exclusif d'Antoine.

- **Interaction centrale** : la voix (wake word « Pure-Améthyste », STT Parakeet local, TTS Piper).
- **Routage** : chaque requête est évaluée par le moteur de politique (axes Donnée D0-D3, Action A0-A3, Destination T0-T3), puis aiguillée vers le bon fournisseur d'inférence :
  - `ollama/qwen3-4b` (local, NUC) — routeur par défaut, `keep_alive` court ;
  - `tensorx/<modèle>` (privé, BYOK) — sujets sensibles et domotique ;
  - `mistral/<modèle>` — tâches lourdes non sensibles.
- **Fallback** : chaîne paramétrable, confirmation explicite d'Antoine à chaque bascule. Jamais de bascule silencieuse.
- **Au doute de classification** : routage vers le privé, jamais de refus.
- **Sécurité** : contenu tiers = donnée délimitée, jamais instruction ; aucune exposition publique ; sandbox à capacités par connecteur.
- **Mémoire** : archives froides JSONL append-only, index locaux SQLite dérivés ; Markdown = source de vérité pour tout dossier synchronisé.

## Périmètre MVP

Noyau de routing + app vocale Android + notes (Markdown + dictée vocale).
Hors MVP : Proton Mail, messageries, connecteur Home Assistant, frontend web.

## Ordonnancement des chantiers

| Chantier | Contenu | Dépendances |
|---|---|---|
| C0 | Socle projet | — |
| C1 | Noyau de routing et fallbacks | C0, conjoint avec C2 |
| C2 | Moteur de politique (YAML versionné) | C0, conjoint avec C1 |
| C3 | Mémoire (JSONL + SQLite) | C0 |
| C4 | Pipeline vocal serveur (STT/TTS) | C0 |
| C5 | Wake word openWakeWord (PC GPU) | indépendant |
| C6 | App Android | C1+C2+C4+C5 |
| C7 | Notes (Markdown + dictée) | C1+C4 |

## Structure du dépôt

```
noyau/    Service noyau C1 : API HTTP, routage, fallbacks, streaming SSE
politique/  Moteur de politique C2 (à venir)
memoire/    Stockage C3 (à venir)
vocal/      Pipeline vocal serveur C4 (à venir)
app-android/  App vocale C6 (à venir)
```

## Stack

- Python 3.11+, FastAPI, LiteLLM (couche d'appel des modèles, endpoints compatibles OpenAI).
- App Android : Kotlin.
