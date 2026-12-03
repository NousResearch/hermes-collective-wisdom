"""JSON-line bridge for rendered Desktop tests through the real HTTP router/services."""
# pylint: disable=missing-function-docstring
import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from installed_test_support import JsonState
from test_desktop_share_card import SESSION, _pending
from test_desktop_share_inline import DesktopKernel
from hermes_wisdom_plugin.desktop_api import build_router


def main():
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    kernel = DesktopKernel(root)
    # The card prepares via the actual reviewer; host/account IO alone is replaced.
    kernel.suggest = lambda skill, **kwargs: kernel.reviewer.prepare(
        skill, allow_model_review=False, may_apply=kwargs.get("may_apply"))
    kernel.prepared_review = lambda draft, **kwargs: kernel.reviewer.reopen(
        draft, allow_model_review=False, reviewed_hashes=kwargs.get("reviewed_hashes"),
        may_apply=kwargs.get("may_apply"))
    kernel._state = JsonState(root)  # pylint: disable=protected-access
    store = _pending(kernel, sid="sugg-composed-1", session_id=SESSION)
    store.transition("sugg-composed-1", "presented", "presented", skill="reviewed-skill")
    app = FastAPI()
    app.include_router(build_router(lambda: kernel))
    http = TestClient(app)
    for line in sys.stdin:
        request = json.loads(line)
        response = http.request(request.get("method", "GET"), request["path"],
                                json=request.get("body"))
        print(json.dumps({"status": response.status_code, "body": response.json()}), flush=True)


if __name__ == "__main__":
    main()
