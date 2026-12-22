
from fastapi.routing import APIRoute

from app.main import app


def _segs(p): return p.strip("/").split("/")

def test_no_literal_route_shadowed_by_earlier_param_route(client):
    routes = [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/v1")]
    for i, late in enumerate(routes):
        for early in routes[:i]:
            if not (late.methods & early.methods):
                continue
            a, b = _segs(early.path), _segs(late.path)
            if len(a) != len(b) or "path:" in early.path:
                continue
            shadow = all(x == y or (x.startswith("{") and not y.startswith("{")) for x, y in zip(a, b))
            assert not (shadow and a != b), f"{late.path} is shadowed by {early.path}"
