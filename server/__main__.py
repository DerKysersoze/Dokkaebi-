"""`python -m server` — run the gateway (REST + WebSocket) on :8100.

Same app as `uvicorn server.main:app --host 0.0.0.0 --port 8100` (see
server/main.py); this shim keeps the README quickstart literal.
"""

import uvicorn

uvicorn.run("server.main:app", host="0.0.0.0", port=8100)
