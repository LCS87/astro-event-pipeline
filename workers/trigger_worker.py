"""Simulador local das Lambdas: invoca os handlers com eventos mockados.

Uso:
    python workers/trigger_worker.py                      # ingestão NEO real (NASA) -> SQS
    python workers/trigger_worker.py --apod               # ingestão APOD -> SQS
    python workers/trigger_worker.py --source ALL         # NEO + APOD
    python workers/trigger_worker.py --notification       # notificação com evento de exemplo
    python workers/trigger_worker.py --dry-run            # ingestão sem enviar à SQS (só imprime)

Requer as env vars AWS_ENDPOINT_URL etc. (ver .env.example) e o LocalStack no ar
(`make up && make init-aws`), exceto no --dry-run.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "ingestion_lambda"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "notification_lambda"))
sys.path.insert(0, os.path.dirname(__file__))

import ingestion_lambda.handler as ingestion  # noqa: E402
import notification_lambda.handler as notification  # noqa: E402

SAMPLE_EVENT = {
    "topic": "NEO",
    "source": "NASA_NEO",
    "external_id": "99942",
    "title": "99942 Apophis (simulado)",
    "event_date": "2026-12-19",
    "miss_distance_km": "31000000",
    "is_potentially_hazardous": False,
    "url": "https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr=99942",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Simula as Lambdas localmente")
    parser.add_argument("--notification", action="store_true", help="Roda a Lambda de notificação")
    parser.add_argument("--dry-run", action="store_true", help="Não envia mensagens (só imprime)")
    parser.add_argument(
        "--source",
        choices=["NEO", "APOD", "SOLAR_FLARE", "ECLIPSE", "ALL"],
        default="NEO",
    )
    parser.add_argument("--apod", dest="source", action="store_const", const="APOD")
    parser.add_argument("--solar-flare", dest="source", action="store_const", const="SOLAR_FLARE")
    parser.add_argument("--eclipse", dest="source", action="store_const", const="ECLIPSE")
    args = parser.parse_args()

    if args.notification:
        publish = print if args.dry_run else notification._publish_sns  # noqa: SLF001
        result = notification.process_event(
            SAMPLE_EVENT,
            subscribers=[{"user_id": "local", "email": "local@example.com"}],
            publish=lambda msg, subject="": publish(msg) or "dry-run",
            send_email=lambda to, subject, body: print(f"[email p/ {to}] {subject}"),
            log=lambda user_id, event_id, channel, status, msg: print(
                f"[log] user={user_id} event={event_id} channel={channel} status={status}"
            ),
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    if args.dry_run:
        total = 0
        if args.source in ("NEO", "ALL"):
            total += ingestion.process_payload(ingestion.fetch_neo_today(), send=print)
        if args.source in ("APOD", "ALL"):
            total += ingestion.process_apod_payload(ingestion.fetch_apod(), send=print)
        if args.source == "SOLAR_FLARE":
            total += ingestion.process_solar_flare_payload({}, send=print, persist=lambda e: None)
        if args.source == "ECLIPSE":
            total += ingestion.process_eclipse_payload({}, send=print, persist=lambda e: None)
        print(f"Eventos encontrados: {total}")
        return

    result = ingestion.handler({"action": "fetch_nasa_data", "source": args.source})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
