"""
When a claim was made, and when it was last looked at (15 Dec 2026).

A fact's created_at is when its ROW was written, and a rewording writes a new
row. The day after one store was tidied, 419 of its 468 facts looked a day
old, so anything that weighed a fact against something dated (a memory that
disagrees with it) read every one of them as the newer word, the ones carried
forward wrong included. And a fact said to still hold looked exactly as old as
before, so whatever had questioned it would question it again the next night.
Pinned here:

- a fact has the date its claim was first made (claimed_at): a new fact and a
  change of mind are dated when written; a reword and a move keep the date
- a reword is the same claim: nothing resting on it is marked to recheck, and
  a recheck waiting under it stays, because only the words were looked at
- still_holds stamps the fact as confirmed, with or without something waiting
- a store from before the columns gains them, and a claim there reads as old
  as its row
- /facts?since= is new facts and changes of mind, never a reword or a move
- a search hit carries both dates
- a claim's dates can be said outright by whoever knows them, on the live row
  where it stands: no value changes and no history is written
- a recheck can be raised from outside the store: once for each (by, ref),
  never when the fact was written or confirmed after what raises it, cleared
  the way every recheck clears, following a move, and taken back by whoever
  raised it
"""
from __future__ import annotations

import sqlite3
import time

import pytest

from seren_loci.config import LociConfig, StorageConfig
from seren_loci.models.schemas import FactMove, FactWrite
from seren_loci.store import LociStore


def tick():
    """Past one turn of a coarse clock (about 15 ms on Windows)."""
    time.sleep(0.03)


def _set(store, key, value, why="w", **kw):
    return store.set_fact(FactWrite(key=key, value=value, why=why, **kw))


# ── the claim's date ─────────────────────────────────────────────────────────

def test_a_new_fact_is_claimed_when_it_is_written(store):
    f = _set(store, "door", "The door is green.")
    assert f.claimed_at == f.created_at and f.confirmed_at is None
    assert store.get_fact("*", "door").claimed_at == f.created_at


def test_a_change_of_mind_is_a_new_claim(store):
    first = _set(store, "door", "The door is green.")
    tick()
    second = _set(store, "door", "The door is red.", why_changed="painted it")
    assert second.claimed_at == second.created_at > first.claimed_at
    new, old = store.get_history("*", "door")
    assert (new.claimed_at, old.claimed_at) == (second.created_at, first.created_at), "history keeps each row's own"


def test_a_reword_keeps_the_claims_date_and_its_confirmation(store):
    first = _set(store, "door", "The door is green.")
    store.still_holds("*", "door")
    confirmed = store.get_fact("*", "door").confirmed_at
    tick()
    again = _set(store, "door", "Green is the colour of the door.", reworded=True)
    assert again.id != first.id and again.created_at > first.created_at, "a new row, written now"
    assert again.claimed_at == first.claimed_at, "and the claim is as old as it was"
    assert again.confirmed_at == confirmed is not None, "last confirmed when it was"
    live = store.get_fact("*", "door")
    assert (live.value, live.claimed_at, live.confirmed_at) == ("Green is the colour of the door.", first.claimed_at, confirmed)
    tick()
    twice = _set(store, "door", "The door: green.", reworded=True)
    assert twice.claimed_at == first.claimed_at, "reworded again, still the first claim's date"


def test_a_reword_of_nothing_is_a_new_fact_and_says_so(store):
    w = FactWrite(key="door", value="The door is green.", why="w", reworded=True)
    f = store.set_fact(w)
    assert f.claimed_at == f.created_at
    assert any("no live value to reword" in n for n in store.write_notes(w, replaced=False))


def test_a_reword_marks_nothing_resting_on_it_and_leaves_a_waiting_recheck(store):
    _set(store, "paint", "The paint is green.")
    _set(store, "door", "The door is the paint's colour.")
    store.cite("*", "door", "*", "paint")
    w = FactWrite(key="paint", value="Green is the paint.", why="w", reworded=True)
    store.set_fact(w)
    assert store.to_recheck() == [], "the same claim: nothing changed under the door"
    assert not any("marked to recheck" in n for n in store.write_notes(w, replaced=True))

    _set(store, "paint", "The paint is red.", why_changed="a new tin")
    assert [r["key"] for r in store.to_recheck()] == ["door"], "a change of mind still marks it"
    _set(store, "door", "The door matches the paint.", reworded=True)
    assert [r["key"] for r in store.to_recheck()] == ["door"], "reworded without looking: it still waits"
    _set(store, "door", "The door is red.", why_changed="looked")
    assert store.to_recheck() == [], "written again: looked at"


def test_a_move_keeps_both_dates(store):
    first = _set(store, "door", "The door is green.")
    store.still_holds("*", "door")
    confirmed = store.get_fact("*", "door").confirmed_at
    tick()
    moved = store.move_fact(FactMove(key="door", to_project="house", why_changed="filed under the house"))
    assert moved.created_at > first.created_at
    assert (moved.claimed_at, moved.confirmed_at) == (first.claimed_at, confirmed)


# ── looked at, and it still holds ────────────────────────────────────────────

def test_still_holds_stamps_a_fact_whether_or_not_anything_waited(store):
    f = _set(store, "door", "The door is green.")
    tick()
    assert store.still_holds("*", "door") == 0, "nothing was waiting"
    first = store.get_fact("*", "door").confirmed_at
    assert first is not None and first > f.created_at
    tick()
    store.still_holds("*", "door")
    assert store.get_fact("*", "door").confirmed_at > first, "the latest look"
    assert store.get_fact("*", "door").claimed_at == f.claimed_at, "a look is not a new claim"
    assert store.still_holds("*", "no-such-key") == 0


# ── a store from before ──────────────────────────────────────────────────────

def test_a_store_from_before_the_columns_gets_them_and_reads_a_claim_as_old_as_its_row(tmp_db):
    conn = sqlite3.connect(tmp_db)
    conn.executescript("""
        CREATE TABLE facts (
            rowid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, project TEXT NOT NULL,
            key TEXT NOT NULL, value TEXT NOT NULL, why TEXT, source TEXT NOT NULL DEFAULT 'user',
            created_at REAL NOT NULL, superseded_at REAL, superseded_by TEXT,
            extra TEXT NOT NULL DEFAULT '{}', why_changed TEXT);
        CREATE TABLE recheck (
            project TEXT NOT NULL, key TEXT NOT NULL, on_project TEXT NOT NULL, on_key TEXT NOT NULL,
            what TEXT NOT NULL, why_changed TEXT, at REAL NOT NULL,
            PRIMARY KEY (project, key, on_project, on_key));
        INSERT INTO facts VALUES (1, 'a1', '*', 'door', 'The door is green.', 'w', 'user', 100.0, NULL, NULL, '{}', NULL);
    """)
    conn.commit()
    conn.close()
    s = LociStore(LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=None)))
    try:
        old = s.get_fact("*", "door")
        assert (old.claimed_at, old.confirmed_at) == (100.0, None), "as old as its row, which is what it always meant"
        assert [f.key for f in s.list_facts(since=50.0)] == ["door"] and s.list_facts(since=200.0) == []
        assert s.raise_recheck("*", "door", "memory", "m1", at=150.0)["raised"], "the recheck table took its columns too"
        again = s.set_fact(FactWrite(key="door", value="Green, the door.", why="w", reworded=True))
        assert again.claimed_at == 100.0
    finally:
        s.close()


# ── what is new since ────────────────────────────────────────────────────────

def test_since_is_new_facts_and_changes_of_mind_never_a_reword_or_a_move(store):
    _set(store, "door", "The door is green.")
    _set(store, "gate", "The gate is shut.")
    _set(store, "roof", "The roof is slate.")
    _set(store, "well", "The well is dry.")
    tick()
    then = time.time()
    tick()
    _set(store, "door", "Green is the colour of the door.", reworded=True)
    _set(store, "gate", "The gate is open.", why_changed="someone opened it")
    store.move_fact(FactMove(key="roof", to_key="the-roof"))
    _set(store, "barn", "The barn is new.")
    assert sorted(f.key for f in store.list_facts(since=then)) == ["barn", "gate"]
    assert len(store.list_facts()) == 5, "and without it, everything"
    with_history = store.list_facts(since=then, include_superseded=True)
    assert sorted(f.key for f in with_history) == ["barn", "gate"], "the rows retired since were claimed before it"


def test_a_hit_carries_both_dates(store):
    f = _set(store, "door", "The door is green.")
    store.still_holds("*", "door")
    hits, _ = store.search("door")
    assert hits[0].claimed_at == f.claimed_at and hits[0].confirmed_at == store.get_fact("*", "door").confirmed_at


# ── said outright ────────────────────────────────────────────────────────────

def test_a_claims_dates_can_be_said_outright_and_nothing_else_moves(store):
    _set(store, "paint", "The paint is green.")
    f = _set(store, "door", "The door is the paint's colour.")
    store.cite("*", "paint", "*", "door")
    october = f.created_at - 60 * 86400
    got = store.set_dates("*", "door", claimed_at=october)
    assert (got.id, got.value, got.created_at) == (f.id, f.value, f.created_at), "the same row, as it was written"
    assert got.claimed_at == october and got.confirmed_at is None
    assert len(store.get_history("*", "door")) == 1 and store.to_recheck() == [], "no history, nothing marked"
    assert [x.key for x in store.list_facts(since=f.created_at - 1)] == ["paint"], "since goes by the claim"

    looked = f.created_at - 86400
    assert store.set_dates("*", "door", confirmed_at=looked).confirmed_at == looked
    assert store.get_fact("*", "door").claimed_at == october, "one date said, the other left"
    assert not store.raise_recheck("*", "door", "memory", "m-1", at=looked - 5)["raised"], \
        "and a flag is weighed against the dates as they now stand"
    assert store.set_dates("*", "no-such-key", claimed_at=october) is None


def test_a_date_that_cannot_be_is_refused(store):
    f = _set(store, "door", "The door is green.")
    for kw in ({}, {"claimed_at": time.time() + 3600}, {"confirmed_at": time.time() + 3600},
               {"confirmed_at": f.created_at - 3600}):
        with pytest.raises(ValueError):
            store.set_dates("*", "door", **kw)
    assert store.get_fact("*", "door").claimed_at == f.claimed_at


def test_the_dates_route(client):
    made = client.post("/fact", json={"key": "door", "value": "The door is green.", "why": "w"}).json()["fact"]
    then = made["created_at"] - 86400
    got = client.post("/fact/dates", json={"key": "door", "claimed_at": then})
    assert got.status_code == 200 and got.json()["fact"]["claimed_at"] == then and got.json()["fact"]["id"] == made["id"]
    assert client.get("/fact", params={"key": "door"}).json()["claimed_at"] == then
    assert client.post("/fact/dates", json={"key": "door"}).status_code == 400
    assert client.post("/fact/dates", json={"key": "door", "claimed_at": time.time() + 3600}).status_code == 400
    assert client.post("/fact/dates", json={"key": "no-such-key", "claimed_at": then}).status_code == 404


# ── a recheck raised from outside ────────────────────────────────────────────

def test_a_flag_from_outside_is_listed_once_and_rides_on_hits(store):
    _set(store, "door", "The door is green.")
    later = time.time() + 60
    got = store.raise_recheck("*", "door", "memory", "m-17", note="said on Tuesday the door was red", at=later)
    assert got["raised"] and got["why"] is None
    again = store.raise_recheck("*", "door", "memory", "m-17", note="said it again", at=later + 5)
    assert not again["raised"] and again["why"] == "already raised"
    assert store.raise_recheck("*", "door", "memory", "m-18", at=later)["raised"], "another memory is another flag"
    (row,) = store.to_recheck()
    assert (row["key"], row["value"]) == ("door", "The door is green.")
    assert row["because"] == [
        {"by": "memory", "ref": "m-17", "what": "disagrees", "note": "said on Tuesday the door was red", "at": later},
        {"by": "memory", "ref": "m-18", "what": "disagrees", "note": None, "at": later}]
    hits, _ = store.search("door")
    assert hits[0].recheck == ["memory:m-17 disagrees", "memory:m-18 disagrees"]
    assert [r["ref"] for r in store.citations("*", "door")["recheck"]] == ["m-17", "m-18"]


def test_a_flag_older_than_the_fact_stands_is_not_raised(store):
    f = _set(store, "door", "The door is green.")
    got = store.raise_recheck("*", "door", "memory", "m-old", at=f.created_at - 3600)
    assert not got["raised"] and "written or confirmed after" in got["why"] and got["stands_since"] == f.claimed_at
    tick()
    said = time.time()                                   # a memory written after the fact
    tick()
    assert store.raise_recheck("*", "door", "memory", "m-new", at=said)["raised"]
    assert store.still_holds("*", "door") == 1           # looked at: the fact holds
    assert not store.raise_recheck("*", "door", "memory", "m-new", at=said)["raised"], \
        "confirmed after that memory was written: it is not asked again"
    assert store.to_recheck() == []
    assert store.raise_recheck("*", "door", "memory", "m-newer", at=time.time() + 60)["raised"], "a newer one may ask"


def test_a_flag_clears_with_a_rewrite_or_still_holds_and_not_with_a_reword(store):
    _set(store, "door", "The door is green.")
    store.raise_recheck("*", "door", "memory", "m-1", at=time.time() + 60)
    _set(store, "door", "Green is the colour of the door.", reworded=True)
    assert len(store.to_recheck()) == 1, "the words changed, the question stands"
    _set(store, "door", "The door is red.", why_changed="the memory was right")
    assert store.to_recheck() == []


def test_a_flag_follows_a_move_and_can_be_taken_back(store):
    _set(store, "door", "The door is green.")
    store.raise_recheck("*", "door", "memory", "m-1", at=time.time() + 60)
    store.move_fact(FactMove(key="door", to_project="house"))
    (row,) = store.to_recheck()
    assert (row["project"], row["key"], row["because"][0]["ref"]) == ("house", "door", "m-1")
    assert not store.drop_recheck("house", "door", "memory", "someone-else")
    assert store.drop_recheck("house", "door", "memory", "m-1") and store.to_recheck() == []
    assert not store.drop_recheck("house", "door", "memory", "m-1"), "once"


def test_a_flag_needs_a_live_fact_a_by_and_a_ref(store):
    _set(store, "door", "The door is green.")
    with pytest.raises(LookupError):
        store.raise_recheck("*", "no-such-key", "memory", "m-1")
    for by, ref in (("", "m-1"), ("memory", " ")):
        with pytest.raises(ValueError):
            store.raise_recheck("*", "door", by, ref)
    store.forget("*", "door")
    with pytest.raises(LookupError):
        store.raise_recheck("*", "door", "memory", "m-1")


def test_a_flag_and_a_changed_reason_sit_side_by_side(store):
    _set(store, "paint", "The paint is green.")
    _set(store, "door", "The door is the paint's colour.")
    store.cite("*", "door", "*", "paint")
    _set(store, "paint", "The paint is red.", why_changed="a new tin")
    store.raise_recheck("*", "door", "memory", "m-1", at=time.time() + 60)
    (row,) = store.to_recheck()
    kinds = sorted("outside" if "by" in b else "rests-on" for b in row["because"])
    assert kinds == ["outside", "rests-on"]
    assert store.city()["counts"]["recheck"] == 1, "one fact waiting, whatever the number of reasons"
    assert store.still_holds("*", "door") == 2


# ── the routes and the tools ─────────────────────────────────────────────────

def test_the_routes(client):
    first = client.post("/fact", json={"key": "door", "value": "The door is green.", "why": "w"}).json()
    assert first["reworded"] is False and first["fact"]["claimed_at"] == first["fact"]["created_at"]
    tick()
    then = time.time()
    tick()
    again = client.post("/fact", json={"key": "door", "value": "Green, the door.", "why": "w", "reworded": True}).json()
    assert again["reworded"] is True and again["fact"]["claimed_at"] == first["fact"]["claimed_at"]
    client.post("/fact", json={"key": "gate", "value": "The gate is open.", "why": "w"})
    assert [f["key"] for f in client.get("/facts", params={"since": then}).json()["facts"]] == ["gate"]

    held = client.post("/fact/still-holds", params={"key": "door"}).json()
    assert held["cleared"] == 0 and held["confirmed_at"] > first["fact"]["created_at"]
    assert client.post("/fact/still-holds", params={"key": "no-such-key"}).json()["confirmed_at"] is None

    flag = {"key": "door", "by": "memory", "ref": "m-1", "note": "said the door was red", "at": time.time() + 60}
    assert client.post("/fact/recheck", json=flag).json()["raised"] is True
    assert client.post("/fact/recheck", json=flag).json()["raised"] is False
    because = client.get("/recheck").json()["facts"][0]["because"]
    assert because == [{"by": "memory", "ref": "m-1", "what": "disagrees", "note": "said the door was red", "at": flag["at"]}]
    assert client.post("/search", json={"query": "door"}).json()["hits"][0]["recheck"] == ["memory:m-1 disagrees"]
    assert client.post("/fact/recheck", json={**flag, "key": "no-such-key"}).status_code == 404
    assert client.post("/fact/recheck", json={**flag, "by": ""}).status_code == 400
    assert client.delete("/fact/recheck", params={"key": "door", "by": "memory", "ref": "m-1"}).status_code == 200
    assert client.delete("/fact/recheck", params={"key": "door", "by": "memory", "ref": "m-1"}).status_code == 404
    assert client.get("/recheck").json()["count"] == 0


def test_the_tools(tmp_path):
    pytest.importorskip("mcp")
    from seren_loci.mcp.tools import LociToolImpl
    cfg = LociConfig(storage=StorageConfig(db_path=str(tmp_path / "loci.db"), embedding_model=None))
    s = LociStore(cfg)
    try:
        house = LociToolImpl(s, cfg)
        assert house.set_fact(key="door", value="The door is green.", why="w")["reworded"] is False
        first = s.get_fact("*", "door")
        tick()
        assert house.set_fact(key="door", value="Green, the door.", why="w", reworded=True)["reworded"] is True
        assert s.get_fact("*", "door").claimed_at == first.claimed_at
        held = house.still_holds(key="door")
        assert held["ok"] and held["cleared"] == 0 and held["confirmed_at"] and "confirmed" in held["note"]
        assert not house.still_holds(key="no-such-key")["ok"]
        s.raise_recheck("*", "door", "memory", "m-1", note="said the door was red", at=time.time() + 60)
        (row,) = house.facts_to_recheck()["facts"]
        assert row["because"][0]["by"] == "memory" and row["because"][0]["note"] == "said the door was red"
    finally:
        s.close()
