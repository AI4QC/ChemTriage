from chemconsensus.tools import search


class _FakeConn:
    def __init__(self) -> None:
        self._payload = None
        self.closed = False

    def send(self, payload) -> None:
        self._payload = payload

    def poll(self) -> bool:
        return self._payload is not None

    def recv(self):
        return self._payload

    def close(self) -> None:
        self.closed = True


class _FakeProcess:
    def __init__(self, target, args, *, behavior: str) -> None:
        self._target = target
        self._args = args
        self._behavior = behavior
        self.exitcode = None
        self._alive = False
        self.terminated = False

    def start(self) -> None:
        if self._behavior == "ok":
            self._target(*self._args)
            self.exitcode = 0
        elif self._behavior == "crash":
            self.exitcode = -6
        elif self._behavior == "timeout":
            self._alive = True

    def join(self, timeout=None) -> None:
        return None

    def is_alive(self) -> bool:
        return self._alive

    def terminate(self) -> None:
        self.terminated = True
        self._alive = False
        self.exitcode = -15


class _FakeContext:
    def __init__(self, *, behavior: str) -> None:
        self.behavior = behavior
        self.parent_conn = _FakeConn()
        self.child_conn = self.parent_conn

    def Pipe(self, duplex=False):
        return self.parent_conn, self.child_conn

    def Process(self, target, args):
        return _FakeProcess(target, args, behavior=self.behavior)


def test_search_web_returns_results_from_isolated_worker(monkeypatch) -> None:
    context = _FakeContext(behavior="ok")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)
    monkeypatch.setattr(
        search,
        "_ddgs_search_worker",
        lambda query, max_results, conn: conn.send(("ok", [{"title": "hit", "href": "u", "body": "b"}])),
    )

    results = search.search_web("acetone")

    assert results == [{"title": "hit", "href": "u", "body": "b"}]


def test_search_web_returns_empty_when_subprocess_crashes(monkeypatch) -> None:
    context = _FakeContext(behavior="crash")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)

    results = search.search_web("acetone")

    assert results == []


def test_search_web_returns_empty_when_subprocess_times_out(monkeypatch) -> None:
    context = _FakeContext(behavior="timeout")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)

    results = search.search_web("acetone")

    assert results == []
