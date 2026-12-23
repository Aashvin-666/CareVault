"""ORM events that seal/unseal the columns listed in sealed_columns.SPECS per profile. Imported at the end of app/models/__init__.py. UNVERIFIED."""
from sqlalchemy import event, inspect, text
from sqlalchemy.orm import object_session
from sqlalchemy.orm.attributes import set_committed_value

import app.models as M
from app.core import profile_crypto as PC
from app.core.envelope import KeyErased
from app.core.sealed import Sealed
from app.core.sealed_columns import SPECS
from app.models import uid

_cache: dict[tuple, str] = {}


def _profile(conn, spec, target) -> str:
    fk = spec["fk"]
    key_val = target.__dict__.get(fk) if fk else None
    if spec["by_fk"] is None and key_val and fk == "profile_id":
        return key_val                                   # row carries its profile directly
    if fk == "id" and key_val:
        return key_val                                   # the profile row itself
    ck = (spec["model"], key_val or ("id", target.__dict__.get("id")))
    pid = _cache.get(ck)
    if pid is None:
        if key_val and spec["by_fk"]:
            pid = conn.execute(text(spec["by_fk"]), {"i": key_val}).scalar()
        else:
            pid = conn.execute(text(spec["by_id"]), {"i": target.id}).scalar()
        if pid is None:
            raise LookupError(f"no profile for {spec['model']}")
        if len(_cache) > 8192:
            _cache.clear()
        _cache[ck] = pid
    return pid


def _register(spec) -> None:
    cls, attrs = getattr(M, spec["model"]), spec["attrs"]

    @event.listens_for(cls, "before_insert")
    @event.listens_for(cls, "before_update")
    def _seal_before_write(mapper, conn, target):
        if not PC.enabled():
            return
        if spec["model"] == "Profile" and target.id is None:
            target.id = uid()                            # default=uid runs after this event; the key needs the id now
        state, stash = inspect(target), {}
        for a in attrs:
            v = target.__dict__.get(a)
            if v is None or isinstance(v, Sealed) or not state.attrs[a].history.has_changes():
                continue
            stash[a] = v
            setattr(target, a, PC.seal(_profile(conn, spec, target), v))
        if stash:
            target.__dict__["_mp_plain"] = stash

    @event.listens_for(cls, "after_insert")
    @event.listens_for(cls, "after_update")
    def _restore_plaintext_in_memory(mapper, conn, target):
        for a, v in target.__dict__.pop("_mp_plain", {}).items():
            set_committed_value(target, a, v)

    def _unseal_loaded(target, names=None):
        sess = object_session(target)
        for a in names or attrs:
            v = target.__dict__.get(a)
            if not (isinstance(v, str) and v.startswith(PC.PREFIX)):
                continue
            pid = _profile(sess.connection(), spec, target)
            try:
                plain = PC.unseal(pid, v)
            except KeyErased:
                plain = PC.ERASED_TEXT
            set_committed_value(target, a, plain)

    @event.listens_for(cls, "load")
    def _on_load(target, context):
        _unseal_loaded(target)

    @event.listens_for(cls, "refresh")
    def _on_refresh(target, context, names):
        _unseal_loaded(target, [a for a in (names or attrs) if a in attrs])


for _spec in SPECS:
    _register(_spec)
