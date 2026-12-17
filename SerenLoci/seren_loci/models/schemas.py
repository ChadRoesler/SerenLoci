"""
seren_loci.models.schemas
════════════════════════════════════════════════════════════════════════

The left brain's records.

Where SerenLoci holds fuzzy, episodic memories ("we ground on the embedder
migration for weeks, it was a slog"), Loci holds FACTS - addressable, keyed,
exactly one live value each:

        { project, key, value, why }

The shape that separates this hemisphere from the other: a locus has an
ADDRESS. You go *to* it and get THE thing - you don't grope around for
something that rhymes. Method-of-loci, memory palace. That's why the value is
deterministic and the supersede rule is strict: one live value per key,
old ones kept as history, NEVER blended.

`why` is load-bearing, not decoration. The whole point of a logic store is the
hard-won reason a fact is shaped the way it is ("GGML_CUDA_NO_VMM must be set
at COMPILE time - the env var isn't honored at runtime"). The value tells you
what; the why is what stops you re-learning it the painful way.

A fact is anything its inhabitant holds as fact: a project's convention, a
decision, a contract between two people, a thought of their own they mean to
keep. Whoever lives in a Loci keeps it; the store tells them what it sees
(write notes) and never rewrites a fact on its own.

`why_changed` is the other reason: why a value stopped being the live answer
(superseded, retired, moved). It sits on the RETIRED row, so the new value's
why stays about the fact and the history reads like a log (19 Oct 2026: with
nowhere else to go, change notes had been landing in the new why and fattening
it).
"""
from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, computed_field, model_validator


# Reserved project scope meaning "true everywhere, not tied to one project".
# The fundamentals tier: "camelCase is life", "braces on a new line in posh",
# "write code like the next reader is a psychopath who knows where you live".
# A concrete project name ("seren-memory") is the per-project tier - the
# targeted variant. Same split as nano/xavier/dgx prebuilts: cross-platform
# truths vs the per-board override.
FUNDAMENTALS = "*"


class Source(str, Enum):
    USER = "user"
    MODEL = "model"
    IMPORT = "import"
    SYSTEM = "system"


def _new_id() -> str:
    return uuid.uuid4().hex


class Figure(BaseModel):
    """An exhibit a fact cites: a wiring photo, a screenshot of the error, a
    diagram. The bytes sit in the figures folder under their sha256 and
    nothing else (seren_sinew.blobs); this row is every word about them, on
    the fact that cites them. A figure is never the fact - the fact is a
    sentence with a key, searchable and supersedable, and the figure is what
    the sentence points at: "see figure". A superseded value keeps its own
    figures in history, like everything else; a new value cites what it
    cites (set_fact's `keep`, or a `figure:<digest>` to cite one again)."""
    digest: str = Field(..., description="sha256 of the bytes; the file's name in the figures folder.")
    bytes: int
    mime: Optional[str] = Field(None, description="What it is, from its first bytes - never from a filename.")
    caption: Optional[str] = Field(None, description="What it shows, if the fact is not enough.")
    source: Optional[str] = Field(None, description="Where it was taken from (a gallery path, a URL).")
    kept_at: float = Field(default_factory=time.time)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def file(self) -> str:
        """A name to show it under: figure-<digest start><ext>. A harness
        that keeps a tool's pictures in a chat (Symposium) picks this up."""
        from seren_sinew.blobs import file_name
        return file_name("figure", self.digest, self.mime)


class Fact(BaseModel):
    """One addressable locus: a (project, key) -> value, plus the WHY."""
    id: str = Field(default_factory=_new_id)
    project: str = FUNDAMENTALS
    key: str
    value: str
    why: Optional[str] = None
    source: Source = Source.USER
    created_at: float = Field(default_factory=time.time)
    # WHEN THE CLAIM WAS FIRST MADE (15 Dec 2026). created_at is when THIS ROW was
    # written, and a rewording writes a new row: the day after a tidy, 419 of one
    # store's 468 facts looked a day old, and anything that weighs a fact against
    # something dated (a memory that disagrees with it) read every one of them as
    # the newer word. A reword (FactWrite.reworded) and a move keep the date of the
    # claim they carry; a new fact and a change of mind are dated when they are
    # written. Blank on a row from before the column, where it reads as created_at.
    claimed_at: Optional[float] = None
    # The last time someone looked and said it still holds (still_holds). None:
    # nobody has. A fact stands as of the later of claimed_at and confirmed_at.
    confirmed_at: Optional[float] = None

    # Supersede bookkeeping. A LIVE fact has superseded_at = None. When a new
    # value lands for the same (project, key), the old row gets stamped here
    # and a forward link in superseded_by - kept as history, never surfaced by
    # default, never blended into the new value.
    superseded_at: Optional[float] = None
    superseded_by: Optional[str] = None
    # Why this row stopped being the live answer, when whoever retired it
    # said. Only ever set on a retired row. A superseded_by that names a row
    # at another (project, key) is a move.
    why_changed: Optional[str] = None

    extra: dict[str, Any] = Field(default_factory=dict)
    # The exhibits this row cites: the rows, never the bytes. look_at_fact
    # shows them.
    figures: list[Figure] = Field(default_factory=list)

    @property
    def is_live(self) -> bool:
        return self.superseded_at is None

    @model_validator(mode="after")
    def _a_claim_is_dated(self):
        if self.claimed_at is None:
            self.claimed_at = self.created_at
        return self


class FactWrite(BaseModel):
    """Inbound payload to set/replace a fact. No id/timestamps - the store
    assigns those. project defaults to fundamentals if omitted.

    why_changed: when this replaces a live value, why it changed. Kept on the
    value it replaces; with nothing to replace, there is nowhere to keep it
    (a write note says so).

    reworded: this says what the live value already says, in other words. The
    claim keeps the date it was first made (claimed_at) and the date it was last
    confirmed; the facts resting on it are not marked to recheck, and a recheck
    waiting under it stays, because nothing was looked at but the wording. It is
    the writer's word: nothing here can tell a rewording from a change of mind
    (a real change is usually the smaller edit). With no live value to reword it
    is a new fact, dated now, and a write note says so."""
    project: str = FUNDAMENTALS
    key: str
    value: str
    why: Optional[str] = None
    why_changed: Optional[str] = None
    reworded: bool = False
    source: Source = Source.USER
    extra: dict[str, Any] = Field(default_factory=dict)


class FactMove(BaseModel):
    """Input shape for POST /fact/move: the live value at (project, key) goes
    to (to_project, to_key), either defaulting to where it is now. The old
    address is retired with why_changed; its history stays where it was
    written and the new address's history follows the move back to it."""
    project: str = FUNDAMENTALS
    key: str
    to_project: Optional[str] = None
    to_key: Optional[str] = None
    why_changed: Optional[str] = None


class FigureWrite(BaseModel):
    """Input shape for POST /fact/figures: which live fact, where the figure
    is now (a path under figures.sources, a URL under one of its prefixes,
    or figure:<digest> to cite one the store already holds), and what it
    shows."""
    project: str = FUNDAMENTALS
    key: str
    source: str
    caption: Optional[str] = None


class FactDates(BaseModel):
    """Input shape for POST /fact/dates: say outright when the claim at
    (project, key) was first made, when it was last confirmed, or both. For
    whoever KNOWS: a copy of another store carrying its dates across, or
    putting right a tidy that reworded facts without saying so. The live row
    is stamped where it stands; no value changes and no history is written."""
    project: str = FUNDAMENTALS
    key: str
    claimed_at: Optional[float] = None
    confirmed_at: Optional[float] = None


class RecheckRaise(BaseModel):
    """Input shape for POST /fact/recheck: something OUTSIDE the store says the
    live value at (project, key) may no longer hold. The store raises a recheck
    itself when a fact another rests on changes; this is the door for everything
    else that can know better than a fact does, a memory newer than it first.

    `by` is who raises it ("memory", "hippocampus", a person) and `ref` what of
    theirs it is about (a memory's id): one flag for each (by, ref), however
    often it is raised. `at` is the date of what they hold. A fact written or
    confirmed after that date has already answered it, and nothing is raised."""
    project: str = FUNDAMENTALS
    key: str
    by: str
    ref: str
    what: str = "disagrees"
    note: Optional[str] = None
    at: Optional[float] = None


class SearchRequest(BaseModel):
    query: str
    # None = search every scope (fundamentals + all projects). A concrete
    # project narrows to that project, optionally folding in fundamentals.
    project: Optional[str] = None
    n_results: int = 10
    include_fundamentals: bool = True   # when project set, also fold cross-project truths
    include_superseded: bool = False    # history is off by default; on, retired values join
                                        # the exact rung (below the live one) and the lexical
                                        # lane; the vector lane stays live-only
    with_citations: bool = False        # each live hit carries what it rests on (rests_on), live
                                        # facts with ids, so a fan can hang them off the hit
                                        # (the Callosum's citation edges) with no second call


class SearchHit(BaseModel):
    id: str
    project: str
    key: str
    value: str
    why: Optional[str] = None

    # Normalized 0..1 relevance - the SCC common currency. An exact-key hit is
    # 1.0 (it IS the thing). Lexical/vector hits land below it. This is the
    # score the corpus callosum compares against SerenLoci's lane-weighted
    # score, so the merge is apples-to-apples instead of cosine-vs-keyhit.
    score: float
    match_kind: str                     # "exact" | "hybrid" | "lexical"
    source: Optional[str] = None
    raw_distance: Optional[float] = None  # hybrid hits with a vector lane; None otherwise
    # History, when a search asked for it (include_superseded). A live hit is
    # the current answer; a retired one says so and carries when it retired.
    live: bool = True
    superseded_at: Optional[float] = None
    why_changed: Optional[str] = None   # a retired hit's reason, when one was given
    # When the claim was first made and when it was last said to still hold
    # (Fact.claimed_at, Fact.confirmed_at): what a reader weighs the hit's age by.
    claimed_at: Optional[float] = None
    confirmed_at: Optional[float] = None
    # How many exhibits the fact cites. A count: a hit stays light, and
    # look_at_fact shows them.
    figures: int = 0
    # Something this fact rests on changed under it (23 Oct 2026): which
    # address and how ("seren-hippocampus/hippocampus-loop superseded"). A
    # reader takes the hit as possibly stale until it is rechecked.
    recheck: Optional[list[str]] = None
    # What this fact rests on, when the search asked (with_citations): the cited
    # facts as they read now, each {id, project, key, value, why, because}, the
    # because being the citation's own reason. Live hits only; None when not asked.
    rests_on: Optional[list[dict[str, Any]]] = None
    # On a /by_name hit (match_kind "name"): which of the asked names this fact
    # answered to. None on every other kind of hit.
    matched_names: Optional[list[str]] = None
    strength: Optional[float] = None          # /by_name only: the matched names weighed by how rare each is here
    witness: Optional[str] = None             # /by_name only: key | chamber | pair | word (a word alone is unvouched)


class SearchResponse(BaseModel):
    query: str
    project: Optional[str]
    hits: list[SearchHit]
    finder: str                         # "hybrid" | "lexical" - which discovery path served


class NameSearchRequest(BaseModel):
    """/by_name: the facts filed under any of these names (store.by_name)."""
    names: list[str] = Field(default_factory=list,
                             description="Names to match (any-of): a project, a key, or words of either.")
    # The same names as they came, one set per thing that carried them (a memory's
    # tags). A word out of a key needs a second witness from the SAME set; with no
    # sets the names are one set. Names given both ways are simply all asked.
    sets: Optional[list[list[str]]] = None
    # How what answers is ranked: "count" (most names answered, exact first, then
    # nearest: what shipped) or "rarity" (the names weighed by how rare each is,
    # times nearness). witness_first sorts a word alone behind everything vouched
    # for. own_share is how much of a chamber's or key's own words names it.
    order: str = "count"
    witness_first: bool = False
    own_share: float = 0.5
    n_results: int = Field(default=5, ge=1, le=50)
    # Fact ids to leave out: what the caller already holds, so only NEW facts come back.
    exclude_ids: list[str] = Field(default_factory=list)
    # The question being asked, when there is one. The names still decide who is
    # in; the order is their weight times the fact's nearness to the question.
    query: Optional[str] = None


class NameSearchResponse(BaseModel):
    names: list[str]
    hits: list[SearchHit]
    finder: str                         # which finder ordered a tie when a question came along
