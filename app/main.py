"""FastAPI application entry point.

Run:  uvicorn app.main:app --host 127.0.0.1 --port 8765
"""
import threading
import time

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import STATIC_ROOT, HOST, PORT
from . import db
from . import jira_client as jc
from .routes import views, api

app = FastAPI(title="YoboLabs — Jira Live", docs_url=None, redoc_url=None)

app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")
app.include_router(views.router)
app.include_router(api.router)


def _cache_refresher():
    # Refresh in the background every 240s (< the 600s TTL) so caches are always warm.
    while True:
        try:
            jc.warm_caches(force=True)
        except Exception:
            pass
        time.sleep(240)


@app.on_event("startup")
def _startup():
    db.init_db()
    threading.Thread(target=_cache_refresher, daemon=True).start()


if __name__ == "__main__":
    import uvicorn
    print(f"Live+editable Jira view on http://{HOST}:{PORT}/")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
