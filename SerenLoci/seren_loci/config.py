"""
seren_loci.config
════════════════════════════════════════════════════════════════════════

Loads seren-loci.yaml into a typed config object. Same pattern as
SerenMemory: defaults -> yaml -> env (later wins). Deliberately parallel so
the two services feel like siblings to anyone operating both.

Loci keeps its OWN pydantic config classes on purpose: operator-edited yaml
benefits from pydantic's validation, and the config *shape* isn't a shared
contract. What IS shared with SerenMeninges is the security-critical bit -
token resolution (ServerConfig.resolve_bearer -> seren_meninges.resolve_token)
- so "where does the secret come from" is identical across every service.

Resolution order (later wins):
    1. Defaults (this file)
    2. seren-loci.yaml (path from --config or ./seren-loci.yaml)
    3. Environment variables (SEREN_LOCI_*)
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional, Union

import yaml
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)


class ServerConfig(BaseModel):
    # Loopback, like every Seren service since seren-meninges 2.3.0. The yaml
    # path goes through the shared `ServerConfig.from_dict` in load_config, so
    # the fallback rule is the family's, not a second copy of it. This default
    # is for a LociConfig built in code with no yaml at all.
    host: str = "127.0.0.1"
    # Neighbor convention: memory 7420, margin 7421, loci 7422. No cute
    # base-36 derivation - just the next free port in the family.
    port: int = 7422
    # Token POINTERS - config holds a pointer to the secret, not (ideally) the
    # secret itself. Pick one; precedence is inline > keyring > env (see
    # resolve_bearer). Empty across all three = no auth (dev / trusted LAN).
    bearer_token: str = ""           # inline literal (escape hatch / tests)
    bearer_token_env: str = ""       # NAME of an env var holding the token
    bearer_token_keyring: str = ""   # "service/username" into the OS keychain
    # The operator's written consent to an open bind with no token; without it
    # host beyond loopback + no token refuses to start at boot. See
    # seren_meninges.exposure. Filled from the yaml through the shared block.
    allow_open_lan: bool = False

    def resolve_bearer(self) -> str:
        """The token this service requires of callers ("" == open). Resolved
        through SerenMeninges so every Seren service does it identically:
        inline literal, OS keychain, or an env var - first one present wins."""
        from seren_meninges import resolve_token
        return resolve_token(
            inline=self.bearer_token or None,
            keyring_ref=self.bearer_token_keyring or None,
            env_var=self.bearer_token_env or None,
        )


class StorageConfig(BaseModel):
    # The WHOLE left brain is one sqlite file. No server, no daemon, no second
    # process. Nano-floor by construction: this runs on the 4GB laptop that
    # started all of this.
    db_path: str = "~/.seren-loci/loci.db"

    # OPTIONAL associative finder.
    #   None / "" -> the store runs EMBEDDING-FREE: exact-key + FTS5 lexical
    #                only. Zero vector deps, no torch, the cheapest floor.
    #   a model   -> a sqlite-vec finder is built over the facts so the
    #                "this smells like that CUDA thing" associative jump works.
    #
    # Additive, not load-bearing: the floor needs no embedder; naming one is
    # the ceiling. Same structural-opt-in spirit as Margin's "don't install" -
    # the capability arrives by config presence, not a feature flag you have to
    # remember to turn off. sqlite-vec / sentence-transformers are only
    # imported when this is set, so the dep-free path never touches them.
    embedding_model: Optional[str] = None
    embedding_device: str = "cpu"
    # Where sentence-transformers caches downloaded model weights.
    # None / "" -> defaults to <db_path parent>/models/ at runtime (see
    # LociConfig.resolved_model_cache_path). Set explicitly to share weights
    # across services (e.g. point both SerenLoci and SerenMemory at the same
    # dir) or to put them on a larger volume. Overridable via
    # SEREN_LOCI_EMBEDDING_CACHE_PATH. Only created when an embedder is
    # configured; the embedding-free floor never touches this path.
    embedding_cache_path: Optional[str] = None
    # How much a match on the WORDS counts beside a match on the meaning when a
    # hybrid store ranks its hits (0..1; store._hybrid_score). 1.0 is full
    # strength. What suits depends on what the store holds and how it is asked,
    # and the measurements pull both ways (25 Nov 2026, right fact first, 1.0
    # against 0.5): where facts are looked up by their exact terms the words
    # earn their keep (orkrail 0.97 against 0.91, mycelium 0.90 against 0.81);
    # where people ask in their own words they get in the way (Vellmarch player
    # voice 0.61 against 0.64, its fat-fact pack 0.39 against 0.52, a persona's
    # own facts 0.73 against 0.77). So: a knob per install, full strength by
    # default. Not read by an embedding-free store, which has only the words.
    words_weight: float = 1.0
    # A fact is one short claim; its why can be long (design note, 25 Nov
    # 2026: cutting ten facts from a median of about 110 tokens to about 25,
    # the rest moved into their whys, put four more of them first for the
    # question that asked for them and moved none down). A write whose value
    # runs past this many tokens is answered with a note saying so, never
    # refused. Counted with the embedder's own tokenizer when there is one,
    # estimated (about 1.3 a word) when not. 0 = no note.
    fact_max_tokens: int = 64
    # HOW a match on the words is scored in a hybrid store (29-30 Nov 2026).
    #   "flat"      the default: FTS5's bm25 with only its length penalty
    #               taken out (b = 0). The same rarity, the same credit for
    #               saying a word twice; a long fact is not marked down.
    #   "bm25"      FTS5's bm25 as it was through 5.8: a fact is marked down
    #               for being long.
    #   "coverage"  which of the question's words the fact has, each weighed
    #               by how rare it is in this store, and nothing else.
    #               Measured and kept only as a knob: it needs words_weight
    #               0.5 to win anything and loses on exact identifiers.
    # Why flat: facts come in families (auth_owner, auth_port, auth_slo,
    # auth_jwt_leeway), and a fact is meant to be short with a long why. A
    # question that says "auth" matches every sibling on that one word, bm25
    # puts the short ones first (a fact whose value is "99.9%" beats one with
    # a sentence of why), and that order outvotes the vector: on helix-lived
    # the right fact was the NEAREST of its family by vector and came
    # seventh. Measured, right fact first, bm25 against flat at full weight:
    # in-process over 13 sets and 696 questions 458 against 507, nearly all
    # of it a pack of long facts (33 against 81 of 84) and level elsewhere;
    # through Probe's Docker harness over 10 sets and 201 fact questions, 4
    # lost and none gained, all on sets asked by exact identifiers (orkrail,
    # mycelium), while the Corpus Callosum over it scored better (59
    # briefings, MRR 0.788 against 0.825). Set "bm25" for a store looked up
    # mostly by exact names and part numbers.
    words_mode: str = "flat"


class TlsConfig(BaseModel):
    # Same corp-proxy escape hatch as SerenMemory. Off by default; opt-in via
    # seren-loci[corp] + tls.trust_system_store: true.
    trust_system_store: bool = False


class UpdatesConfig(BaseModel):
    """\"Is there a newer seren-loci\" checking. Cosmetic, opt-outable.

    Needs seren-meninges[updates]. Without it the check reports
    status="unavailable" rather than silently reading as "you're current" -
    see seren_meninges/updates.py for why that distinction is load-bearing.
    """
    enabled: bool = True
    check_interval_hours: float = 6.0
    index_url: str = "https://pypi.org/pypi/{distribution}/json"
    allow_prerelease: bool = False


class BackupConfig(BaseModel):
    """Snapshots of what this service keeps (seren_sinew.stores): a copy of
    the store plus a plain export, taken on the service's own schedule so a
    standalone install is covered with nothing else running. GET /stores says
    what is kept; POST /stores/snapshot takes one now."""
    enabled: bool = True
    # Where snapshots go. Blank = a `backups` folder beside the store. Point
    # it at another disk: a copy on the same disk survives a bad migration or
    # a bug, not a dead disk.
    dir: str = ""
    # A snapshot whenever the newest is older than this. 0 = never on its own
    # (something else - a person, Lodestar - asks for them).
    every_hours: float = 24.0
    # The newest keep_daily are kept, then one a week for keep_weekly weeks.
    keep_daily: int = 14
    keep_weekly: int = 8
    # THE RESTORE. A snapshot folder (or its .tar.gz) to put back at startup,
    # and why. Only into an EMPTY store: a store that holds anything is never
    # overwritten, and the key is then passed by with a line in the log. There
    # is no route and no tool for this, on purpose - it is these two keys and
    # a restart. See seren_sinew.stores.restore_at_startup.
    restore_from: str = ""
    restore_reason: str = ""
    # How an archive is compressed when one is handed over: gz (default), xz
    # (about half the size on a database) or none.
    compress: str = "gz"


class FiguresConfig(BaseModel):
    """The exhibits a fact cites - a wiring photo, a screenshot of the error,
    a diagram - kept in a folder beside the database (seren_sinew.blobs),
    named by their hash; every word about them is a row in loci.db, on the
    fact that cites them. A figure is never the fact: the fact is a sentence
    with a key, and the figure is what the sentence points at. In the same
    snapshot as the facts.

    sources: where a figure may be taken from - folders on this box (the
    Workbench gallery, a chat's files) and URL prefixes. Nothing listed means
    nothing can be kept, and the refusal says so."""
    enabled: bool = True
    dir: str = ""                           # blank = `figures` beside the database
    max_bytes: int = 256 * 1024 * 1024      # one figure
    max_total: int = 32 * 1024 * 1024 * 1024  # the folder
    sources: list[Union[str, dict[str, Any]]] = []   # a folder, a URL prefix, or {url, bearer_token | bearer_token_env}


class ViewerConfig(BaseModel):
    """How the viewer draws this store.

    home_project: one project the City treats as the home of whoever lives
    with this store: its tower stands third (after the fundamentals and the
    stack's own) and wears a warm rose instead of a hue from the spiral.
    Blank, the default: no project is anyone's home and none is singled out.
    Each install names its own; nothing is reserved for a name in the code."""
    home_project: str = ""


class LociConfig(BaseModel):
    server: ServerConfig = Field(default_factory=ServerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    tls: TlsConfig = Field(default_factory=TlsConfig)
    updates: UpdatesConfig = Field(default_factory=UpdatesConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)
    figures: FiguresConfig = Field(default_factory=FiguresConfig)
    viewer: ViewerConfig = Field(default_factory=ViewerConfig)

    def resolved_backup_dir(self) -> Path:
        """Where snapshots go: backup.dir, or `backups` beside the database."""
        if self.backup.dir.strip():
            return Path(os.path.expanduser(self.backup.dir)).resolve()
        return self.resolved_db_path().parent / "backups"

    def resolved_figures_dir(self) -> Path:
        """Where figures go: figures.dir, or `figures` beside the database."""
        if self.figures.dir.strip():
            return Path(os.path.expanduser(self.figures.dir)).resolve()
        return self.resolved_db_path().parent / "figures"

    def resolved_db_path(self) -> Path:
        """Expand ~, ensure the parent dir exists, return an absolute Path."""
        p = Path(os.path.expanduser(self.storage.db_path)).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def resolved_model_cache_path(self) -> Path:
        """Absolute path for sentence-transformers model weights.

        If storage.embedding_cache_path is set, use that (expanded + resolved).
        Otherwise derive from the DB parent so the full data layer lives together:
            ~/.seren-loci/loci.db  ->  ~/.seren-loci/models/

        The directory is created here so _load_embedder never has to care.
        Only called from _build_finder, which already short-circuits when no
        embedder is configured, so the models/ dir is never created on the floor.
        """
        if self.storage.embedding_cache_path:
            p = Path(os.path.expanduser(self.storage.embedding_cache_path)).resolve()
        else:
            p = Path(os.path.expanduser(self.storage.db_path)).resolve().parent / "models"
        p.mkdir(parents=True, exist_ok=True)
        return p


def _apply_env_overrides(cfg: LociConfig) -> LociConfig:
    env = os.environ
    if v := env.get("SEREN_LOCI_PORT"):
        cfg.server.port = int(v)
    if v := env.get("SEREN_LOCI_HOST"):
        cfg.server.host = v
    if v := env.get("SEREN_LOCI_BEARER_TOKEN"):
        cfg.server.bearer_token = v
    if v := env.get("SEREN_LOCI_BEARER_TOKEN_ENV"):
        cfg.server.bearer_token_env = v
    if v := env.get("SEREN_LOCI_BEARER_TOKEN_KEYRING"):
        cfg.server.bearer_token_keyring = v
    if v := env.get("SEREN_LOCI_DB_PATH"):
        cfg.storage.db_path = v
    if v := env.get("SEREN_LOCI_EMBEDDING_CACHE_PATH"):
        cfg.storage.embedding_cache_path = v
    if v := env.get("SEREN_LOCI_EMBEDDING_MODEL"):
        cfg.storage.embedding_model = v
    if (v := env.get("SEREN_LOCI_HOME_PROJECT")) is not None:
        cfg.viewer.home_project = v.strip()
    if v := env.get("SEREN_LOCI_TRUST_SYSTEM_STORE"):
        cfg.tls.trust_system_store = v.lower() in ("1", "true", "yes", "on")
    # Update checking is cosmetic, so it gets a deploy-time off switch that
    # needs no config file - handy for a systemd unit or a locked-down box
    # that must not make outbound calls.
    if (v := os.getenv("SEREN_LOCI_UPDATES_ENABLED")) is not None:
        cfg.updates.enabled = v.strip().lower() in ("1", "true", "yes", "on")
    return cfg


def load_config(path: Optional[str] = None) -> LociConfig:
    """Load config from YAML (if present) + env overrides. A missing file is
    fine - defaults + env is a valid zero-config dev experience."""
    data: dict[str, Any] = {}

    candidate = path or os.environ.get("SEREN_LOCI_CONFIG") or "seren-loci.yaml"
    cfg_path = Path(os.path.expanduser(candidate))
    if cfg_path.is_file():
        try:
            # encoding= IS NOT OPTIONAL. Without it Python uses the LOCALE
            # codec - cp1252 on Windows - and seren-loci.yaml.sample opens
            # with a `# ═══` banner (U+2550 -> E2 95 90), so byte 0x90 raises
            # UnicodeDecodeError at position 4. Unguarded, that took the
            # service down at STARTUP: copy the sample, run on Windows, and
            # SerenLoci refuses to boot.
            with open(cfg_path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except Exception as ex:  # noqa: BLE001
            # Lenient parse, matching the rest of the family. LOUD, though -
            # a config that isn't being read is the expensive kind of silence.
            log.warning("could not read %s: %s — using defaults + env", cfg_path, ex)
            data = {}

    data["server"] = _shared_server_block(data.get("server"))
    cfg = LociConfig(**data)
    cfg = _apply_env_overrides(cfg)
    return cfg


def _shared_server_block(raw: Any) -> dict[str, Any]:
    """Normalise the yaml `server:` block through seren-meninges.

    ONE RULE FOR THE WHOLE FAMILY - see SerenMemory's twin of this function.
    Loci keeps its own pydantic ServerConfig for the shape the rest of this
    module is built on, and feeds it the shared library's answer.
    """
    from dataclasses import asdict

    from seren_meninges.config import ServerConfig as SharedServer

    shared = SharedServer.from_dict(raw if isinstance(raw, dict) else {},
                                    default_port=7422)
    return asdict(shared)
