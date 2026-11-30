"""
How a match on the words is scored in a hybrid store (storage.words_mode, 29-30 Nov 2026).

FTS5's bm25 marks a fact down for being long, so among siblings that match a
question on one shared word the short ones came first whatever the vector said,
and a fact with a real why lost to one without. "flat" is bm25 with only that
length penalty taken out, and it is the default. Pinned here:

- flat is the default; bm25 and coverage stay settable
- under flat, siblings that share the asked word once tie, however long each is
- under flat, saying the word twice still counts for more (bm25's saturation kept)
- an identifier is read as one phrase: 'rail-car-0' does not match 'rail-car-4'
- coverage is a share, 0..1: no length, no repeats
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from seren_loci.config import LociConfig, StorageConfig  # noqa: E402
from seren_loci.models.schemas import FactWrite  # noqa: E402

P = "svc"
LONG_WHY = ("The gateway clock drifts by a few seconds under load, so tokens issued near the "
            "boundary were refused; this window was widened after that incident and is "
            "reviewed every quarter against the measured drift.")


def _set(store, key, value, why=None):
    return store.set_fact(FactWrite(project=P, key=key, value=value, why=why))


def _family(store):
    """Three facts that all answer to 'auth' once, one of them with a long why."""
    short = _set(store, "auth_slo", "99.9%")
    port = _set(store, "auth_port", "8443")
    leeway = _set(store, "auth_jwt_leeway", "30 seconds", why=LONG_WHY)
    _set(store, "billing_port", "9000")
    return short, port, leeway


def test_flat_is_the_default_and_the_others_stay_settable():
    assert StorageConfig().words_mode == "flat"
    for mode in ("bm25", "coverage"):
        assert LociConfig(storage=StorageConfig(words_mode=mode)).storage.words_mode == mode


def test_under_flat_siblings_sharing_the_word_tie_however_long_each_is(store):
    short, port, leeway = _family(store)
    flat = store._word_score("auth", [P], "flat")
    assert flat(short) > 0
    assert flat(short) == flat(port) == flat(leeway), "the long why costs nothing; the vector decides between them"


def test_under_flat_saying_the_word_twice_still_counts_for_more(store):
    _family(store)
    twice = _set(store, "gateway_depends_on_auth", "auth, for every request")
    once = _set(store, "auth_owner", "the platform team")
    flat = store._word_score("auth", [P], "flat")
    assert flat(twice) > flat(once) > 0


def test_an_identifier_is_one_phrase(store):
    zero = _set(store, "unit_rail-car-0_armor", "heavy")
    four = _set(store, "unit_rail-car-4_armor", "light")
    for mode in ("flat", "coverage"):
        score = store._word_score("rail-car-0", [P], mode)
        assert score(zero) > 0 and score(four) == 0, mode


def test_coverage_is_a_share_with_no_length_and_no_repeats(store):
    short, _port, leeway = _family(store)
    twice = _set(store, "gateway_depends_on_auth", "auth, for every request")
    cover = store._word_score("auth port", [P], "coverage")
    assert cover(short) == cover(leeway) == cover(twice), "each has 'auth' and not 'port'"
    both = store._word_score("auth port", [P], "coverage")(_port)
    assert 0 < cover(short) < both <= 1.0
