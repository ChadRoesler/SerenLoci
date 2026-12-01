"""
/by_name: the association door (26 Nov 2026).

An episodic store can be asked "what carries this topic tag"; a fact has no tag,
but it has a NAME, its project and key: a memory's topic tags are the parallel
to a fact's keys. This is the twin lookup, so an episode tagged with a thing can
bring the facts about that thing. Pinned here:

- a fact answers to a name that IS its project or its key, or whose every word
  is a word of its project or key; '*' answers to nothing; exact words only
- ranked by how many of the asked names it answers to, then newest; with a
  question and a finder, a tie goes to the fact nearest the question first
- each hit says which names matched, is marked "name", and scores below an
  exact hit's 1.0
- exclude_ids leaves out what the caller holds; only live facts answer
- over HTTP, and an empty ask is an empty answer, not an error
- a name counts by how rare it is here, times the fact's nearness to the question
- the witness: tags that have at least half of a chamber's or a key's own words name
  it and stand; a word out of a longer key needs a second word from the SAME set (one
  set per memory), and a word alone is marked and last
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from seren_loci.models.schemas import FactWrite  # noqa: E402

import pytest  # noqa: E402

# Nearness needs the vector lane; without sqlite_vec a hybrid store falls back to
# the words alone, and there is no distance to order by.
needs_vec = pytest.mark.skipif(importlib.util.find_spec("sqlite_vec") is None,
                               reason="sqlite_vec not installed: no vector lane")


def _set(store, key, value="v", project="*", why=None):
    f = store.set_fact(FactWrite(project=project, key=key, value=value, why=why))
    time.sleep(0.002)          # created_at breaks ties; give each fact its own instant
    return f.id


def _keys(hits):
    return [h.key for h in hits]


def test_a_fact_answers_to_its_project_its_key_and_the_words_of_either(store):
    _set(store, "own-mcp-door", project="seren-kitchen")
    _set(store, "where-the-kitchen-runs", project="seren-kitchen")
    _set(store, "vpn-access", project="alice")
    _set(store, "seren-license")
    _set(store, "kitchen-builtins", project="seren-workbench")
    filed = _keys(store.by_name(["seren-kitchen"]))
    assert set(filed[:2]) == {"own-mcp-door", "where-the-kitchen-runs"}, "a project by its name: the facts filed under it lead"
    assert filed[2:] == ["kitchen-builtins"], \
        "then a fact that only has the name's words between its project and key (seren-workbench / kitchen-builtins)"
    assert _keys(store.by_name(["vpn"])) == ["vpn-access"], "a word of a key"
    assert _keys(store.by_name(["vpn-access"])) == ["vpn-access"], "a key whole"
    assert set(_keys(store.by_name(["kitchen"]))) == {"own-mcp-door", "where-the-kitchen-runs", "kitchen-builtins"}, \
        "a word of a project or of a key"
    assert _keys(store.by_name(["license"])) == ["seren-license"]
    assert store.by_name(["*"]) == [] and store.by_name(["licence"]) == [], "'*' is no name, and a spelling is not forgiven"
    assert store.by_name(["vp"]) == [] and store.by_name(["acces"]) == [], "whole words only"
    assert store.by_name([]) == [] and store.by_name(["", "  "]) == []


def test_more_names_answered_first_then_the_newest(store):
    old = _set(store, "vpn-access", project="alice")
    _set(store, "kitchen-builtins", project="seren-workbench")
    new = _set(store, "vpn-client")
    both = _set(store, "where-the-kitchen-runs", value="behind the vpn", project="seren-kitchen")
    hits = store.by_name(["vpn", "kitchen", "runs"])
    assert hits[0].id == both and hits[0].matched_names == ["kitchen", "runs"], "two of the three names"
    assert [h.id for h in hits[1:]].index(new) < [h.id for h in hits[1:]].index(old), "then the newer of two that answer one"
    assert all(h.match_kind == "name" and 0 < h.score < 1.0 for h in hits)
    assert hits[0].score > hits[-1].score and hits[-1].matched_names in (["vpn"], ["kitchen"])
    assert [h.id for h in store.by_name(["vpn", "kitchen", "runs"], n_results=1)] == [both]
    assert both not in [h.id for h in store.by_name(["vpn", "kitchen", "runs"], exclude_ids=[both])]


def test_only_live_facts_answer(store):
    _set(store, "vpn-access", value="old", project="alice")
    _set(store, "vpn-access", value="new", project="alice")
    hits = store.by_name(["vpn"])
    assert [h.value for h in hits] == ["new"] and hits[0].live is True


@needs_vec
def test_with_a_question_a_tie_goes_to_the_nearest_fact(hybrid_store):
    s = hybrid_store
    _set(s, "vpn-access", value="reached as alice")             # no why: its whole text is "vpn-access  reached as alice"
    _set(s, "vpn-client", value="stays on version 2")
    assert _keys(s.by_name(["vpn"])) == ["vpn-client", "vpn-access"], "no question: the newest first"
    asked = s.by_name(["vpn"], query="vpn-access  reached as alice")
    assert _keys(asked) == ["vpn-access", "vpn-client"], "a question: the fact it sits nearest leads"
    assert asked[0].raw_distance is not None and asked[0].raw_distance < asked[1].raw_distance
    assert all(h.raw_distance is None for h in s.by_name(["vpn"])), "no question, no distance"


def test_a_question_without_a_finder_orders_by_date(store):
    _set(store, "vpn-access")
    _set(store, "vpn-client")
    assert _keys(store.by_name(["vpn"], query="how do I reach the vpn")) == ["vpn-client", "vpn-access"]


def test_over_http(client):
    for key, project in (("own-mcp-door", "seren-kitchen"), ("vpn-access", "alice")):
        assert client.post("/fact", json={"project": project, "key": key, "value": "v"}).status_code == 200
    r = client.post("/by_name", json={"names": ["seren-kitchen", "vpn"]})
    assert r.status_code == 200
    body = r.json()
    assert {h["key"]: h["matched_names"] for h in body["hits"]} == {"own-mcp-door": ["seren-kitchen"], "vpn-access": ["vpn"]}
    assert body["names"] == ["seren-kitchen", "vpn"] and body["finder"] in ("lexical", "hybrid")
    held = body["hits"][0]["id"]
    again = client.post("/by_name", json={"names": ["seren-kitchen", "vpn"], "exclude_ids": [held], "query": "anything"}).json()
    assert held not in [h["id"] for h in again["hits"]] and len(again["hits"]) == 1
    assert client.post("/by_name", json={"names": []}).json()["hits"] == []
    plain = client.post("/search", json={"query": "vpn-access"}).json()["hits"][0]
    assert plain["matched_names"] is None, "an ordinary search hit carries no such list"
    assert plain["witness"] is None and plain["strength"] is None
    sets = client.post("/by_name", json={"sets": [["vpn"], ["kitchen", "door"]]}).json()
    assert sets["names"] == ["vpn", "kitchen", "door"], "asked by sets alone: the names are theirs"
    assert {h["key"]: h["witness"] for h in sets["hits"]} == {"own-mcp-door": "chamber", "vpn-access": "key"}
    assert [h["key"] for h in sets["hits"]] == ["own-mcp-door", "vpn-access"] and all(h["strength"] > 0 for h in sets["hits"])


def test_a_small_chamber_outweighs_a_big_one(store):
    # A name counts by how rare it is here: one that a single fact answers to says more
    # than one that ten do. Each store weighs by its own population.
    for i in range(10):
        _set(store, f"voice-note-{i}", project="seren-lyceum")
    rare = _set(store, "the-mirror", project="telescope")
    hits = store.by_name(["seren-lyceum", "telescope"], n_results=50, order="rarity")
    assert hits[0].id == rare and hits[0].matched_names == ["telescope"] and hits[0].witness == "chamber"
    assert all(h.strength < hits[0].strength and h.witness == "chamber" for h in hits[1:]) and len(hits) == 11
    held = store.by_name(["seren-lyceum", "telescope"], n_results=50, exclude_ids=[rare], order="rarity")
    assert held[0].strength == hits[1].strength, "what the caller holds still counts as carrying the name"


def test_a_word_out_of_a_key_needs_a_second_witness_from_the_same_memory(store):
    # The chamber is a tag; a key is a title, and one word out of it is only a claim.
    # A memory tagged 'sleep, hammock' is about someone napping, not about this fact.
    _set(store, "the-whole-sleep-cycle-overview-map", project="seren-hippocampus")
    one = lambda **kw: store.by_name(**kw)[0].witness                       # noqa: E731
    assert one(sets=[["sleep", "hammock"]]) == "word", "one word, and nothing else on that memory vouches for it"
    assert one(sets=[["sleep", "hippocampus"]]) == "chamber", "the same memory names the chamber"
    assert one(sets=[["sleep", "seren-hippocampus"]]) == "chamber"
    assert one(sets=[["sleep", "cycle"]]) == "pair", "a second word of the key, off the same memory"
    assert one(sets=[["sleep cycle"]]) == "pair", "or one tag that covers two of its words"
    assert one(sets=[["sleep"], ["cycle"]]) == "word", "a second word off a DIFFERENT memory is no witness"
    assert one(sets=[["sleep"], ["cycle", "the-whole-sleep-cycle-overview-map"]]) == "key", "the best any one set gives it"
    assert one(sets=[["sleep", "cycle", "map"]]) == "key", "half of its six words: by then the tags are naming it"
    _set(store, "vpn-access", project="alice")
    assert {h.key: h.witness for h in store.by_name(sets=[["vpn"]])} == {"vpn-access": "key"}, \
        "a short key is nearly a name: one word of two is half of it"
    assert one(names=["sleep", "cycle"]) == "pair", "no sets: the names are one set"
    assert store.by_name(sets=[["sleep"], ["cycle"]])[0].matched_names == ["sleep", "cycle"], "who matched is still everything asked"
    assert store.by_name(sets=[[], ["  "]]) == [] and store.by_name() == []


def test_the_vouched_come_before_a_word_alone_however_rare(store):
    for key in ("own-mcp-door", "where-the-kitchen-runs", "fridge-sheets"):
        _set(store, key, project="seren-kitchen")
    alone = _set(store, "how-to-reach-the-vpn", project="alice")
    hits = store.by_name(sets=[["vpn"], ["kitchen"]], n_results=50, witness_first=True)
    assert [h.witness for h in hits] == ["chamber", "chamber", "chamber", "word"]
    plain = store.by_name(sets=[["vpn"], ["kitchen"]], n_results=50)
    assert plain[0].id == alone and plain[0].witness == "word", \
        "not asked for, the witness is reported and sorts nothing: the newest of four that answer one name leads"
    assert hits[-1].id == alone and hits[-1].strength > hits[0].strength, "the rarer name, and still last: nothing vouches for it"


@needs_vec
def test_with_a_question_nearness_can_overrule_the_rarer_name(hybrid_store):
    # Rarity ahead of nearness was no better than a bare count. The weight is multiplied
    # by the fact's nearness to the question, so the big chamber's fact that IS the thing
    # asked about leads the small chamber's fact that is about something else.
    from seren_loci import store as store_mod
    s = hybrid_store
    for key in ("release-train", "release-notes"):
        _set(s, key, value="filler", project="ops")
    on_subject = _set(s, "release-day", value="ships on friday", project="ops")
    off_subject = _set(s, "feeding-times", value="zebras at noon", project="zoo")
    assert s.by_name(["ops", "zoo"], n_results=50, order="rarity")[0].id == off_subject, "no question: the rarer chamber leads"
    asked = s.by_name(["ops", "zoo"], n_results=50, order="rarity",
                      query=store_mod._finder_texts("ops", "release-day", "ships on friday", None)[0])
    by = {h.id: h for h in asked}
    assert by[off_subject].strength > by[on_subject].strength and by[on_subject].raw_distance < by[off_subject].raw_distance
    assert asked[0].id == on_subject, "a question: specific AND on the subject"


def test_one_word_of_a_long_chamber_name_is_not_the_chamber(store):
    # The tag 'birds' (about birds in general) is not the project birds-eye-camera. A tag
    # names a chamber when it has at least half of the words that are the chamber's own;
    # a word many chambers carry ('seren') is nobody's own.
    _set(store, "the-route", project="birds-eye-camera")
    _set(store, "own-mcp-door", project="seren-kitchen")
    _set(store, "voice-goal", project="seren-lyceum")
    _set(store, "satellites-ride", project="seren-corpus-callosum")
    how = lambda *tags: {h.key: h.witness for h in store.by_name(sets=[list(tags)], n_results=50)}   # noqa: E731
    assert how("birds") == {"the-route": "word"}, "one word of three"
    assert how("birds", "eye") == {"the-route": "pair"}, "two tags off one memory, a word each: they vouch for each other"
    assert how("birds-eye") == {"the-route": "chamber"} and how("birds-eye-camera") == {"the-route": "chamber"}
    assert how("kitchen") == {"own-mcp-door": "chamber"}, "'seren' is on three chambers of four: kitchen is the whole of its own"
    assert how("callosum") == {"satellites-ride": "chamber"}, "half of corpus-callosum"
    assert how("seren") == {"own-mcp-door": "word", "voice-goal": "word", "satellites-ride": "word"}, \
        "the word every chamber carries names none of them"
    third = {h.key: h.witness for h in store.by_name(sets=[["birds"]], n_results=50, own_share=0.3)}
    assert third == {"the-route": "chamber"}, "the half is a number: at a third, one word of three names it"
    whole = {h.key: h.witness for h in store.by_name(sets=[["callosum"]], n_results=50, own_share=1.0)}
    assert whole == {"satellites-ride": "word"}, "and at the whole, half of corpus-callosum does not"
