"""Client de test SSE : envoie une requête au noyau, affiche le flux d'événements,
gère la confirmation interactive d'une bascule de fallback."""

import argparse
import json
import sys
import uuid

import httpx


def parse_sse(lignes: list[str]) -> dict | None:
    event, data = None, None
    for ligne in lignes:
        if ligne.startswith("event: "):
            event = ligne[7:].strip()
        elif ligne.startswith("data: "):
            data = ligne[6:]
    if event and data:
        d = json.loads(data)
        d["type"] = event
        return d
    return None


def main() -> int:
    p = argparse.ArgumentParser(description="Client de test SSE du noyau Pure-Améthyste")
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--texte", default="Bonjour Pure-Améthyste, quelle est la météo demain ?")
    p.add_argument("--auto-confirme", action="store_true",
                   help="confirme automatiquement toute bascule de fallback")
    args = p.parse_args()

    corps = {
        "session_id": uuid.uuid4().hex,
        "device_id": "client-test",
        "text": args.texte,
        "locale": "fr-FR",
    }
    with httpx.Client(timeout=httpx.Timeout(300, connect=5)) as client:
        tampon: list[str] = []
        with client.stream("POST", f"{args.url}/v1/requests", json=corps) as rep:
            rep.raise_for_status()
            for ligne in rep.iter_lines():
                if ligne.strip():
                    tampon.append(ligne)
                    continue
                event = parse_sse(tampon)
                tampon = []
                if event is None:
                    continue
                if event["type"] == "token":
                    print(event["text"], end="", flush=True)
                elif event["type"] == "token_reset":
                    # Le fournisseur précédent est tombé en cours de streaming :
                    # les tokens partiels affichés sont à écarter.
                    print(f"\n[token_reset] écarte le texte partiel de {event.get('depuis')} ",
                          end="", flush=True)
                elif event["type"] == "pending_confirmation":
                    print(f"\n[pending_confirmation {event['id']}] {json.dumps(event['payload'], ensure_ascii=False)}")
                    if args.auto_confirme:
                        rep_conf = client.post(
                            f"{args.url}/v1/confirmations/{event['id']}",
                            json={"accepte": True},
                        )
                        print(f"[confirmation auto envoyée : {rep_conf.status_code}]")
                    else:
                        choix = input("Basculer vers le fournisseur suivant ? (o/n) ").strip().lower()
                        client.post(
                            f"{args.url}/v1/confirmations/{event['id']}",
                            json={"accepte": choix.startswith("o")},
                        )
                elif event["type"] == "error":
                    print(f"\n[error] {event['message']}")
                elif event["type"] == "done":
                    print(f"\n[done] fournisseur={event.get('fournisseur')}")
                    return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
