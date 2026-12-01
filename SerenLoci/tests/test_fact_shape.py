"""
A write is told when its fact is shaped badly (30 Nov 2026). Notes, never refusals.

A fact is one short claim and its why can be long. Cutting ten facts from a
median of about 110 tokens to about 25 (the rest moved into their whys) put
four more of them first for the question that asked for them. And an embedder
reads a window (MiniLM: 256 word-pieces) and drops the rest without a word, so
the end of a long why, often the reason itself, gets no vector. Pinned:

- a short fact gets no note
- a long fact is noted, counted in the embedder's own tokens when it has some
- storage.fact_max_tokens moves the line, and 0 turns the note off
- on a store with no embedder the count is an estimate and the note says so
- a why past the window is noted with its count; estimated, and said to be,
  when the embedder's tokenizer cannot be reached
- POST /fact and the set_fact tool carry the notes
"""
from __future__ import annotations

import importlib.util
import math

import pytest

from seren_loci import store as store_mod
from seren_loci.config import LociConfig, StorageConfig
from seren_loci.models.schemas import FactWrite
from seren_loci.store import LociStore

needs_vec = pytest.mark.skipif(importlib.util.find_spec("sqlite_vec") is None,
                               reason="sqlite_vec not installed: no vector lane")
WINDOW = 256


def _words(n: int, stem: str = "word") -> str:
    return " ".join(f"{stem}{i}" for i in range(n))


class _WordTokenizer:
    """One token a word, plus the two special tokens a BERT tokenizer adds."""
    def __call__(self, text, add_special_tokens=True, truncation=False, verbose=True):
        ids = list(range(len(text.split())))
        return {"input_ids": ids + ([0, 0] if add_special_tokens else [])}


class _Embedder:
    """A tiny embedder with a 256-token window and a tokenizer."""
    max_seq_length = WINDOW
    tokenizer = _WordTokenizer()
    dim = 16

    def __init__(self, name: str):
        self._name = name

    def get_sentence_embedding_dimension(self) -> int:
        return self.dim

    def encode(self, texts, normalize_embeddings: bool = True):
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in t.lower().split()[:WINDOW]:
                v[hash(w) % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class _NoTokenizer(_Embedder):
    """Names its window, but has no tokenizer to count with."""
    tokenizer = None


def _floor(tmp_db, **storage) -> LociStore:
    return LociStore(LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model=None, **storage)))


def _hybrid(tmp_db, monkeypatch, cls=_Embedder) -> LociStore:
    monkeypatch.setattr(store_mod, "_load_embedder", lambda name, device, cache_folder=None: cls(name))
    return LociStore(LociConfig(storage=StorageConfig(db_path=tmp_db, embedding_model="stub")))


def _write(store, **kw):
    w = FactWrite(**{"key": "k", "value": "v", "why": "w", **kw})
    store.set_fact(w)
    return store.write_notes(w, replaced=False)


def test_a_short_fact_gets_no_note(store):
    assert _write(store, key="gateway_port", value="the gateway listens on 8443",
                  why="the platform team moved it off 443 for the proxy") == []


def test_a_long_fact_on_the_floor_is_noted_as_an_estimate(store):
    (note,) = _write(store, value=_words(60))
    assert "the fact runs about 78 tokens" in note, "60 words at about 1.3 a word"
    assert "estimated: this store has no embedder to count with" in note
    assert "past this store's 64" in note and "move the rest into the why" in note
    assert store.get_fact("*", "k").value == _words(60), "a note, never a refusal"


def test_the_setting_moves_the_line(tmp_db):
    tight = _floor(tmp_db, fact_max_tokens=10)
    (note,) = _write(tight, value=_words(12))
    assert "past this store's 10" in note
    assert _write(tight, value=_words(7)) == [], "7 words, about 10 tokens: on the line, not past it"
    tight.close()
    off = _floor(tmp_db, fact_max_tokens=0)
    assert _write(off, value=_words(500)) == [], "0 turns the note off"
    off.close()
    assert StorageConfig().fact_max_tokens == 64


@needs_vec
def test_a_long_fact_is_counted_in_the_embedders_own_tokens(tmp_db, monkeypatch):
    s = _hybrid(tmp_db, monkeypatch)
    (note,) = _write(s, value=_words(70))
    assert "the fact runs 70 tokens, past this store's 64" in note, "counted, not estimated"
    assert "about" not in note and "estimated" not in note
    assert _write(s, value=_words(60)) == []
    s.close()


@needs_vec
def test_a_why_past_the_window_is_noted_with_its_count(tmp_db, monkeypatch):
    s = _hybrid(tmp_db, monkeypatch)
    (note,) = _write(s, value="short", why=_words(300, "reason"))
    # the why lane embeds the address + the why: 'k' + 300 words + 2 special tokens
    assert "why part" in note and "runs to 303" in note and f"first {WINDOW} tokens" in note
    assert "last 47 are in no vector" in note and "put it first" in note
    assert _write(s, value="short", why=_words(200)) == []
    s.close()


@needs_vec
def test_without_a_tokenizer_the_counts_are_estimates_and_say_so(tmp_db, monkeypatch):
    s = _hybrid(tmp_db, monkeypatch, cls=_NoTokenizer)
    notes = _write(s, value=_words(70), why=_words(300, "reason"))
    fact, why = notes
    assert "the fact runs about 91 tokens (estimated: the embedder's tokenizer was not reachable)" in fact
    assert "why part" in why and "runs to about" in why and "estimated" in why
    s.close()


def test_the_route_carries_the_notes(client):
    r = client.post("/fact", json={"key": "fat", "value": _words(80), "why": "w"}).json()
    assert r["ok"] and any("the fact runs about" in n for n in r["notes"])


def test_the_tool_carries_the_notes(tmp_path):
    pytest.importorskip("mcp")
    from seren_loci.mcp.tools import LociToolImpl
    cfg = LociConfig(storage=StorageConfig(db_path=str(tmp_path / "loci.db"), embedding_model=None))
    s = LociStore(cfg)
    t = LociToolImpl(s, cfg).set_fact(key="fat-too", value=_words(80), why="w")
    assert t["ok"] and any("move the rest into the why" in n for n in t["notes"])
    s.close()
