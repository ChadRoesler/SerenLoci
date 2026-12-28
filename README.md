# SerenLoci

**The left brain.** A keyed facts-and-logic store for the Seren constellation -
addressable, deterministic, exactly one live value per key.

Where [SerenMemory](https://github.com/ChadRoesler/SerenMemory) (the right
brain) holds fuzzy, episodic memory - *"we ground on the embedder migration for
a week, it was a slog"* - Loci holds **facts**:

``` text
{ project, key, value, why }
```

`camelCase is life`. `braces on a new line in posh`. `GGML_CUDA_NO_VMM=ON must
be set at compile time` - *because the env var isn't honored at runtime on
Jetson*. A locus has an **address**. You go *to* it and get *the* thing - you
don't grope around for something that rhymes.

---

## Why it's shaped like this

**One live value per key, enforced by the database.** Set a new value for a key
and the old one is *superseded* - kept as history, pointed at by the new row,
**never blended**. A vibed-together fact is worse than no fact, so the rule is
strict, and it's not enforced by hope: a `PARTIAL UNIQUE INDEX` makes sqlite
physically refuse a second live row per `(project, key)`.

**Two tiers.** A reserved project of `*` is the *fundamentals* tier -
cross-project truths. A concrete project name (`seren-memory`) is the
per-project tier - the targeted override. Same split as nano/xavier/dgx
prebuilts: the platform-wide truth and the per-board variant.

**The `why` is the point.** A logic store without rationale is just a
dictionary. The value tells you *what*; the why is what stops you re-learning it
the painful way - and it's searchable, so "that CUDA thing" finds a fact whose
*reason* mentions CUDA even when the key doesn't.

**A claim has a date of its own.** `created_at` is when a row was written, and
a rewording writes a new row. `claimed_at` is when the claim was first made (a
rewording sent with `reworded: true` and a move keep it), and `confirmed_at`
the last time `still_holds` said it still holds. A fact stands as of the later
of the two.

---

## The floor is free

Three access rungs, cheapest first:

1. **Exact** - `get_fact(project, key)` returns the live value, deterministically.
   No embedding, no ranking. You know the address, you get the thing.
2. **Lexical** - FTS5 full-text over `(key, value, why)` of the live rows. The
   "I sort of remember the words" path.
3. **Vector** *(additive)* - a [sqlite-vec](https://github.com/asg017/sqlite-vec)
   index for the "this smells like that CUDA thing" associative jump. Built
   **only** when you name an embedder.

Rungs 1 and 2 need nothing but sqlite (stdlib) and the web stack - **no torch,
no GPU, the 4GB-laptop floor**. The vector finder is the ceiling, opted into by
install, never required. *Where does it sit? How much does it need?* - the floor
needs almost nothing.

---

## Install

```bash
pip install seren-loci                 # the floor: exact + FTS5 lexical
pip install seren-loci[vector]         # + the sqlite-vec associative finder (pulls torch)
pip install seren-loci[mcp]            # + the MCP surface (model reaches facts directly)
pip install seren-loci[corp]           # + OS-trust-store TLS for corp-proxied boxes
```

Extras stack: `pip install seren-loci[vector,mcp]`.

## Run

```bash
seren-loci                             # or: python -m seren_loci
seren-loci --config ./seren-loci.yaml
```

Listens on **7422** by default (neighbor convention: memory 7420, margin 7421,
loci 7422).

```bash
# set a fundamental truth
curl -X POST localhost:7422/fact -H 'content-type: application/json' \
  -d '{"key":"posh.brace_style","value":"curly brackets on a new line","why":"readability"}'

# get it back, deterministically
curl 'localhost:7422/fact?key=posh.brace_style'

# discovery search (exact-key first, then the finder)
curl -X POST localhost:7422/search -H 'content-type: application/json' \
  -d '{"query":"cuda runtime"}'
```

---

## API

| Method | Path | What |
| --- | --- | --- |
| POST | `/fact` | Set/replace a fact (strict supersede, `why_changed` kept on the old value). Names the superseded id, or null, and carries `notes`. |
| GET | `/fact` | The live value for `?project=&key=` (project defaults to `*`). 404 if none. |
| GET | `/fact/history` | Every value a key has held, newest first, following moves back. |
| DELETE | `/fact` | Retire (soft-supersede) the live value for a key (`?why_changed=`). |
| POST | `/fact/move` | Move the live value to `{to_project, to_key}` with `why_changed`. 404 nothing live, 409 target taken. |
| GET | `/facts` | List facts in scope (`?project=&include_superseded=&since=`). `since`: the claims made at or after that time. |
| GET | `/counts` | `{live, history, projects}`. |
| POST | `/search` | Exact + finder discovery, ranked. |
| GET | `/` `/health` | Service info / liveness. |

Every search hit carries a normalized **0-1 score**: `exact` is 1.0, `hybrid`
is the vector lane's `1/(1+distance)` and the lexical lane's squashed bm25 fused
with a noisy-OR and capped below 1.0 (RRF only *orders* the candidates; it is
never the emitted score, because a rank-0 in both lanes fuses to the same number
however weak the match), `lexical` is bm25 mapped into 0.05-1.0. That's the
common currency **SerenCorpusCallosum** uses to merge left-brain and right-brain
results on one axis instead of comparing cosines to key-hits. `match_kind` is
one of `exact`, `hybrid`, `lexical`; `finder` says which path served.

History is searchable when you ask: `include_superseded: true` folds every
retired value of a matching key into the exact rung (at 0.9, always below the
live 1.0) and lets the lexical lane see retired rows. The vector lane stays
live-only on purpose - a retired value is not a door. Each hit carries `live`
and `superseded_at` so you can tell which is which.

---

## Config

`seren-loci.yaml` (all optional - defaults are a working zero-config dev setup).
Env vars (`SEREN_LOCI_*`) override the file.

```yaml
server:
  host: 0.0.0.0
  port: 7422
  bearer_token: ""        # empty = no auth (trusted LAN)
storage:
  db_path: ~/.seren-loci/loci.db
  embedding_model:        # null = floor (no torch). name one to light the vector finder.
  embedding_device: cpu
tls:
  trust_system_store: false   # true (+ [corp]) for TLS-intercepting corp proxies
```

---

## Reference

Everything this service takes and answers, in one place. `tests/test_readme_names_everything.py` fails when a config field or a route is missing from this file or from `seren-loci.yaml.sample`, so the list cannot fall behind the code.

### Every config field

All optional: with no file at all the defaults below are what runs. `SEREN_LOCI_*` env vars override the file.

| field | default | what it does |
| --- | --- | --- |
| `server.host` | `127.0.0.1` | The address it listens on. Beyond loopback it needs a token, or `allow_open_lan`. |
| `server.port` | `7422` | The port. |
| `server.bearer_token_env` | empty | The NAME of an env var holding the token callers must present. Empty across all three pointers means no auth. |
| `server.bearer_token_keyring` | empty | The same token, as `service/username` in the OS keychain. |
| `server.bearer_token` | empty | The same token written inline: the escape hatch. Precedence is inline, then keyring, then env. |
| `server.allow_open_lan` | `false` | Written consent to listen beyond loopback with no token. Without it that combination refuses to start. |
| `storage.db_path` | `~/.seren-loci/loci.db` | The whole store: one sqlite file. Back this up. |
| `storage.embedding_model` | none | The optional finder by meaning. None: exact key and words (FTS5) only, with no vector dependencies at all. A model name builds a sqlite-vec index over the facts; exact-key hits still lead at score 1.0. Needs the `[vector]` extra. |
| `storage.embedding_device` | `cpu` | `cpu`, or `cuda`. |
| `storage.embedding_cache_path` | `models` beside the database | Where the model's weights are cached. Point two services at one folder to share them. |
| `storage.words_weight` | `1.0` | With a model set: how much a match on the words counts beside a match on the meaning, 0 to 1. What suits depends on what the store holds and how it is asked: where facts are looked up by their exact terms, the words earn their keep. |
| `storage.words_mode` | `flat` | How a match on the words is scored. `flat`: bm25 with its length penalty taken out, so a long fact is not marked down. `bm25`: as it was through 5.8, a long fact marked down. `coverage`: which of the question's words the fact has, each weighed by how rare it is in this store, and nothing else. |
| `storage.fact_max_tokens` | `64` | A fact is one short claim; its why can be long. A write whose value runs past this many tokens is answered with a note saying so, never refused. |
| `tls.trust_system_store` | `false` | Route outbound TLS through the OS trust store, for a box behind an intercepting proxy whose root CA is not in Python's bundle. Needs the `[corp]` extra. |
| `updates.enabled` | `true` | Ask the package index whether a newer release exists and report it on `GET /`. It never upgrades itself. |
| `updates.check_interval_hours` | `6` | How long an answer is cached. The lookup is never in the request path. |
| `updates.allow_prerelease` | `false` | Offer release candidates too. |
| `updates.index_url` | PyPI's JSON API | Where to ask. Change it for a private index. |
| `backup.enabled` | `true` | Take snapshots of the store. |
| `backup.dir` | `backups` beside the store | Where snapshots go. Point it at another disk: a copy on the same disk survives a bad migration, not a dead disk. |
| `backup.every_hours` | `24` | A snapshot whenever the newest is older than this. 0: never on its own, only when something asks. |
| `backup.keep_daily` | `14` | The newest this-many snapshots are kept... |
| `backup.keep_weekly` | `8` | ...then one a week for this many weeks. |
| `backup.compress` | `gz` | How an archive is compressed when one is handed over: `gz`, `xz` (about half the size on a database) or `none`. |
| `backup.restore_from` | empty | A snapshot folder (or its `.tar.gz`) to put back at startup. Only into an EMPTY store: one that holds anything is never overwritten, and the key is passed by with a line in the log. No route and no tool does this, on purpose: it is these two keys and a restart. |
| `backup.restore_reason` | empty | Why it is being restored, kept with the restore. |
| `figures.enabled` | `true` | Let facts cite figures. |
| `figures.dir` | `figures` beside the database | Where the bytes go, each under its hash. |
| `figures.max_bytes` | 256 MB | The most one may weigh. |
| `figures.max_total` | 32 GB | The most the folder may hold. |
| `figures.sources` | none | Where one may be taken from: a folder on this box, a URL prefix, or `{url, bearer_token_env}` for a source that wants a token. Nothing listed means nothing can be kept, and the tool says so. |
| `viewer.home_project` | none | The one project the City treats as home: its tower stands third and wears the warm hue. |

### Every route

| route | what it does |
| --- | --- |
| `GET /` | What this is, its version, and whether a newer release exists. |
| `GET /health` | Liveness. |
| `GET /viewer` | The viewer. |
| `POST /fact` | Set, or replace, the live value for (project, key). The old value is kept as history. |
| `GET /fact` | The live value for (project, key). Exact address in, the one thing out, no ranking. 404 with no live value. |
| `DELETE /fact` | Retire the live value. The row stays as history, with `why_changed` if given. |
| `POST /fact/move` | Move the live value to another address. The old address is retired and the history follows. |
| `GET /fact/history` | Every value (project, key) has held, newest first. |
| `POST /fact/cite` | (project, key) rests on (on_project, on_key): it holds because that one does. |
| `DELETE /fact/cite` | Take a citation back. |
| `GET /fact/citations` | What the fact rests on, what rests on it, and what changed under it. |
| `POST /fact/still-holds` | Looked at, and it still holds: clears what waited to be rechecked and stamps the fact `confirmed_at`, with or without anything waiting. |
| `POST /fact/dates` | Say outright when the live claim was first made, last confirmed, or both: for a copy that knows, or to put right a tidy that never said `reworded`. No value changes and no history is written. |
| `POST /fact/recheck` | Something outside the store says the live value may no longer hold (`by`, `ref`, `what`, `note`, `at`). One flag for each (`by`, `ref`); none when the fact was written or confirmed after `at`. |
| `DELETE /fact/recheck` | Take back a flag raised from outside. |
| `GET /recheck` | The facts something they rest on has changed under, and the ones something outside the store flagged. |
| `POST /fact/figures` | Cite a figure on the live value, from a path or URL under `figures.sources`. |
| `GET /fact/figures` | The figures the live value cites. |
| `GET /fact/figures/{digest}` | One figure's bytes, only through the live fact that cites it. |
| `DELETE /fact/figures/{digest}` | Take one figure off the live value. |
| `GET /figures` | Every figure kept, once each, newest first, with the facts citing it. |
| `GET /facts` | All live facts, optionally one project's. `include_superseded=true` folds the history in; `since` keeps the claims made at or after a time. |
| `GET /tidy` | Every live fact looked at the way a write is: no why, runs long, a part past the finder's window, project names that read as one, a key under more than one project. Read-only (`facts_to_tidy`). |
| `GET /counts` | `{live, history, projects}`: the store at a glance. |
| `GET /city` | Every live fact as a skyline: a tower per project, a floor per fact, and the skyways between facts that rest on each other. |
| `POST /search` | Find facts. An exact key leads at score 1.0; below it, a match on the words, and on the meaning too when a model is set. |
| `POST /by_name` | The live facts filed under any of `names` (a project, a key, or words of either), by exact name and never by meaning. What lets an episode tagged with a thing bring the facts about that thing. |

## Where it sits in the constellation

- **SerenMemory** - the right brain. Fuzzy, consolidated, episodic. General-purpose AI memory protocol.
- **SerenLoci** - *this*. The left brain. Keyed facts, deterministic, strict-supersede.
- **SerenCorpusCallosum** - fans a query across both hemispheres and merges on the shared score currency.

Build for the floor, not the ceiling. The Nano is the floor, not the cap. AGPL-3.0-or-later. Rip it and win.
