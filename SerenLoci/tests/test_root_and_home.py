"""
What the root says about the embedder, and the City's home project.

- GET / names the configured embedding model ("embedder"), the same value the
  snapshot manifests record, or null on an embedding-free store. It is read from
  config: there while the finder is still warming, and no model is loaded to say it.
  A caller that learns from this store's distances keys what it learned on it.
- viewer.home_project (blank by default) is the one tower the City stands third and
  colours as home. /city hands it to the viewer; nothing in the viewer names a project
  of its own beyond the fundamentals and the stack's.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from seren_loci import store as store_mod  # noqa: E402
from seren_loci.app import create_app  # noqa: E402
from seren_loci.config import LociConfig, StorageConfig, ViewerConfig, load_config  # noqa: E402

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
JS = Path(__file__).resolve().parents[1] / "seren_loci" / "viewer" / "ui" / "scripts.js"


def test_an_embedding_free_store_names_no_embedder(tmp_db):
    cfg = LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=None))
    with TestClient(create_app(cfg)) as c:
        root = c.get("/").json()
    assert "embedder" in root and root["embedder"] is None
    assert root["finder"] == "lexical"


def test_a_configured_embedder_is_named_while_the_finder_is_still_warming(tmp_db, monkeypatch):
    loading, release = threading.Event(), threading.Event()

    def slow_load(name, device, cache_folder=None):
        loading.set()
        release.wait(10)
        raise RuntimeError("no model in a test")          # the store stays on its floor
    monkeypatch.setattr(store_mod, "_load_embedder", slow_load)
    cfg = LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=MODEL))
    try:
        with TestClient(create_app(cfg)) as c:
            assert loading.wait(10), "the warm-up started"
            root = c.get("/").json()
            assert root["embedder"] == MODEL, "named from config, before any model is up"
            assert root["finder_state"] == "warming"
            release.set()
    finally:
        release.set()


def test_the_home_project_is_blank_by_default_and_reaches_the_city(tmp_db, monkeypatch):
    assert ViewerConfig().home_project == ""
    cfg = LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=None))
    with TestClient(create_app(cfg)) as c:
        assert c.get("/city").json()["home_project"] is None, "blank: nobody's home is singled out"
    cfg = LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=None),
                     viewer=ViewerConfig(home_project=" alice "))
    with TestClient(create_app(cfg)) as c:
        city = c.get("/city").json()
    assert city["home_project"] == "alice" and "towers" in city


def test_the_home_project_can_come_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SEREN_LOCI_HOME_PROJECT", "alice")
    assert load_config(str(tmp_path / "none.yaml")).viewer.home_project == "alice"


def test_the_city_names_no_project_of_its_own():
    js = JS.read_text(encoding="utf-8")
    assert "data.home_project" in js, "the home comes from /city"
    start = js.index("function skyCity(")
    body = js[start:js.index("\nfunction ", start + 1)]
    named = {s for s in __import__("re").findall(r'project === "([^"]+)"', body)}
    assert named <= {"*", "seren"}, f"only the fundamentals and the stack's own are named in the code: {named}"
