#!/command/with-contenv bash
set -euo pipefail

echo "[lauschbot_cards] Starte Hörbuch-Karten auf Port 8099…"
cd /app
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --proxy-headers
