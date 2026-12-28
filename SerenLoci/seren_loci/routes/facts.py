"""
Facts routes - /facts, /counts.

Bulk read + operational counts. /facts backs the (future) viewer and any
caller that wants to scan a whole scope; /counts is the cheap liveness-of-data
signal.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Request

router = APIRouter(tags=["facts"])


@router.get("/facts")
async def list_facts(request: Request, project: Optional[str] = None,
                     include_superseded: bool = False, since: Optional[float] = None):
    """All live facts, newest-key-order, optionally scoped to one project.
    Pass include_superseded=true to fold in history rows too (for the audit
    view). `since` (a unix time) keeps the ones whose claim was made at or
    after it: new facts and changes of mind, never a rewording or a move."""
    store = request.app.state.store
    facts = store.list_facts(project=project, include_superseded=include_superseded, since=since)
    return {"count": len(facts), "facts": [f.model_dump() for f in facts]}


@router.get("/recheck")
async def recheck(request: Request):
    """The facts something they rest on changed under (23 Oct 2026), and the
    ones something outside the store flagged (POST /fact/recheck)."""
    rows = request.app.state.store.to_recheck()
    return {"count": len(rows), "facts": rows}


@router.get("/tidy")
async def tidy(request: Request):
    """Every live fact looked at the way a write is (28 Dec 2026): no why,
    runs long, a part past the finder's window, project names that read as
    one, a key under more than one project. Read-only; nothing here is a
    fault, and whoever lives in the store decides what to do."""
    return request.app.state.store.tidy_view()


@router.get("/city")
async def city(request: Request):
    """Every live fact as a skyline: a tower per project, a floor per fact
    (oldest at the bottom), and the skyways between floors - what rests on
    what. Read-only; what the viewer's Skyline draws. home_project is the
    install's viewer.home_project (blank: none), the one tower the City
    stands third and colours as home."""
    out = request.app.state.store.city()
    cfg = getattr(request.app.state, "config", None)
    out["home_project"] = (cfg.viewer.home_project.strip() if cfg is not None else "") or None
    return out


@router.get("/counts")
async def counts(request: Request):
    """{live, history, projects} - the store's at-a-glance state."""
    return request.app.state.store.counts()
