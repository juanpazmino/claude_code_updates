#!/usr/bin/env python3
# © 2026 Juan Pazmino B
"""Decide si toca lanzar el digest de hoy. Lo llama launchd (LaunchDaemon) a las
12:00, al encender el Mac y cada 30 minutos.

Lanza run_updates.sh solo si ya son las 12:00, el correo de hoy no ha salido y hoy
no se ha intentado ya. Un intento al día: si falla a medias, no se repite solo
(repetir regenera y vuelve a desplegar); de ese caso avisa el Vigilante de las webs.
"""
import json
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SENT = ROOT / ".email_sent.json"          # lo escribe send_email.py
ATTEMPT = ROOT / ".last_attempt.log"      # .log: fuera de git y del deploy
NOON = 12


def should_run(now, sent, attempted):
    """now: hora local con zona. sent/attempted: fechas guardadas, o None."""
    today_local = now.strftime("%Y-%m-%d")
    # send_email.py guarda la fecha en UTC con este formato.
    today_sent = now.astimezone(timezone.utc).strftime("%B %d, %Y")
    return now.hour >= NOON and sent != today_sent and attempted != today_local


def read_sent():
    try:
        return json.loads(SENT.read_text()).get("last_sent_date")
    except (OSError, ValueError):
        return None


def online():
    """Recién encendido, la red puede tardar: sin red no se gasta el intento."""
    try:
        socket.create_connection(("api.anthropic.com", 443), timeout=10).close()
        return True
    except OSError:
        return False


def main():
    now = datetime.now().astimezone()
    attempted = ATTEMPT.read_text().strip() if ATTEMPT.exists() else None
    if not should_run(now, read_sent(), attempted) or not online():
        return 0
    # Se apunta antes de lanzar: pase lo que pase, hoy no se repite.
    ATTEMPT.write_text(now.strftime("%Y-%m-%d"))
    return subprocess.call(["/bin/bash", str(ROOT / "run_updates.sh")], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
