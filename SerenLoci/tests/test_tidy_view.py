"""
The tidy-up view (28 Dec 2026): every live fact looked at the way a write is,
in one call, for whoever lives in the store.

Pinned:
- it lists the facts with no why, the ones that run long, and (with an
  embedder) the ones with a part past the finder's window
- project names that read as one, and a key under more than one project
- only what is LIVE: a retired or replaced value is not something to tidy
- it changes nothing
- the route and the tool say the same thing
"""
from __future__ import annotations

import pytest

from seren_loci.config import LociConfig, StorageConfig
from seren_loci.models.schemas import FactWrite
from seren_loci.store import LociStore

from test_fact_shape import _hybrid, _words, needs_vec


def _set(store, project="house", **kw):
    return store.set_fact(FactWrite(**{"project": project, "key": "k", "value": "v", "why": "w", **kw}))


def _addresses(rows):
    return [(r["project"], r["key"]) for r in rows]


def test_a_tidy_store_has_nothing_to_show(store):
    _set(store, key="door", value="The door is green.", why="painted in spring")
    got = store.tidy_view()
    assert got["facts"] == 1
    assert (got["no_why"], got["long"], got["past_the_window"]) == ([], [], [])
    assert got["names_that_read_as_one"] == [] and got["keys_under_more_than_one_project"] == []
    assert got["say"].startswith("1 live fact: 0 have no why, 0 run long")


def test_it_lists_what_a_write_would_have_noted(store):
    _set(store, key="door", value="The door is green.", why="painted in spring")
    _set(store, key="gate", value="The gate squeaks.", why="")
    _set(store, key="shed", value=_words(80), why="it grew")
    got = store.tidy_view()
    assert _addresses(got["no_why"]) == [("house", "gate")]
    assert _addresses(got["long"]) == [("house", "shed")] and "the fact runs about" in got["long"][0]["note"]
    assert "1 has no why, 1 runs long" in got["say"]


def test_names_that_read_as_one_and_a_key_in_two_projects(store):
    _set(store, project="seren-memory", key="port", value="Memory listens on 7250.")
    _set(store, project="SerenMemory", key="cabinet", value="Memory keeps a cabinet.")
    _set(store, project="seren-loci", key="Port", value="Loci listens on 7422.")
    _set(store, project="wren", key="lantern", value="Chad carries one.")
    got = store.tidy_view()
    assert got["names_that_read_as_one"] == [[{"project": "SerenMemory", "facts": 1},
                                              {"project": "seren-memory", "facts": 1}]]
    assert got["keys_under_more_than_one_project"] == [
        {"key": "Port", "written_as": ["Port", "port"], "projects": ["seren-loci", "seren-memory"]}]
    assert "1 project name is written more than one way, 1 key sits under more than one project" in got["say"]


def test_only_what_is_live_and_nothing_is_changed(store):
    _set(store, key="gate", value="The gate squeaks.", why="")
    _set(store, key="gate", value="The gate was oiled.", why="it squeaked")          # replaces the one with no why
    _set(store, key="fence", value="The fence leans.", why="")
    assert store.forget("house", "fence", why_changed="taken down")
    before = [f.model_dump() for f in store.list_facts(include_superseded=True)]
    got = store.tidy_view()
    assert got["facts"] == 1 and got["no_why"] == []
    assert [f.model_dump() for f in store.list_facts(include_superseded=True)] == before


@needs_vec
def test_a_part_past_the_finders_window_is_listed(tmp_db, monkeypatch):
    s = _hybrid(tmp_db, monkeypatch)
    s.set_fact(FactWrite(project="house", key="roof", value="The roof was patched.", why=_words(300, "reason")))
    s.set_fact(FactWrite(project="house", key="door", value="The door is green.", why="painted in spring"))
    got = s.tidy_view()
    assert _addresses(got["past_the_window"]) == [("house", "roof")]
    assert "why part" in got["past_the_window"][0]["notes"][0] and "1 has a part past the finder's window" in got["say"]
    s.close()


def test_the_route_and_the_tool_say_the_same(client, tmp_path):
    client.post("/fact", json={"project": "house", "key": "gate", "value": "The gate squeaks.", "why": ""})
    got = client.get("/tidy").json()
    assert got["facts"] == 1 and _addresses(got["no_why"]) == [("house", "gate")]
    pytest.importorskip("mcp")
    from seren_loci.mcp.tools import LociToolImpl
    cfg = LociConfig(storage=StorageConfig(db_path=str(tmp_path / "loci.db"), embedding_model=None))
    s = LociStore(cfg)
    s.set_fact(FactWrite(project="house", key="gate", value="The gate squeaks.", why=""))
    assert LociToolImpl(s, cfg).facts_to_tidy() == s.tidy_view()
    assert _addresses(LociToolImpl(s, cfg).facts_to_tidy()["no_why"]) == [("house", "gate")]
    s.close()
