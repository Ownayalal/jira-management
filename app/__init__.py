"""Jira Management app package (FastAPI).

This package is the new home of the tool that used to live entirely in the
top-level `live_server.py`. The Jira integration logic is unchanged — it was
split out of the monolith into focused modules:

    config.py      env/.env loading, paths, constants
    jira_client.py the Jira REST layer: session, retry, caches, reads + writes
    rendering.py   builds the HTML fragments the template needs (rows, chips…)
    templating.py  the Jinja2 environment
    db.py          SQLite scaffold (connection + migration runner), no tables yet
    routes/        FastAPI routers (views = the page, api = the write endpoints)
    main.py        the FastAPI app wiring it together

Run with:  uvicorn app.main:app --host 127.0.0.1 --port 8765
"""
