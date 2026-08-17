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
    monkeypatch.setattr(search, "_search_web_duckduckgo_html", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        search,
        "_ddgs_search_worker",
        lambda query, max_results, backend, conn: conn.send(("ok", [{"title": "hit", "href": "u", "body": "b"}])),
    )

    results = search.search_web("acetone")

    assert results == [{"title": "hit", "href": "u", "body": "b"}]


def test_search_web_returns_empty_when_subprocess_crashes(monkeypatch) -> None:
    context = _FakeContext(behavior="crash")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)
    monkeypatch.setattr(search, "_search_web_duckduckgo_html", lambda *args, **kwargs: [])

    results = search.search_web("acetone")

    assert results == []


def test_search_web_returns_empty_when_subprocess_times_out(monkeypatch) -> None:
    context = _FakeContext(behavior="timeout")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)
    monkeypatch.setattr(search, "_search_web_duckduckgo_html", lambda *args, **kwargs: [])

    results = search.search_web("acetone")

    assert results == []


def test_search_web_falls_back_to_duckduckgo_html(monkeypatch) -> None:
    context = _FakeContext(behavior="crash")

    monkeypatch.setattr(search.mp, "get_context", lambda *_: context)
    monkeypatch.setattr(
        search,
        "_search_web_duckduckgo_html",
        lambda *args, **kwargs: [{"title": "fallback", "href": "https://example.com", "body": "snippet"}],
    )

    results = search.search_web("acetone")

    assert results == [{"title": "fallback", "href": "https://example.com", "body": "snippet"}]


def test_duckduckgo_html_unwraps_redirect_links(monkeypatch) -> None:
    html = """
    <html><body>
      <div class="result">
        <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.tcichemicals.com%2FUS%2Fen%2Fp%2FA0054">Acetone | TCI AMERICA</a>
        <a class="result__snippet">Product Number A0054 CAS RN 67-64-1 Purity / Analysis Method: &gt;99.5%</a>
      </div>
    </body></html>
    """

    class _Response:
        ok = True
        text = html

    monkeypatch.setattr(search.requests, "get", lambda *args, **kwargs: _Response())

    results = search._search_web_duckduckgo_html("acetone TCI", max_results=3, timeout_s=5.0)

    assert results == [
        {
            "title": "Acetone | TCI AMERICA",
            "href": "https://www.tcichemicals.com/US/en/p/A0054",
            "body": "Product Number A0054 CAS RN 67-64-1 Purity / Analysis Method: >99.5%",
        }
    ]


def test_start_method_avoids_fork_when_other_threads_run(monkeypatch) -> None:
    """Forking a multi-threaded process is unsafe and corrupts the parent.

    The consensus engine reaches search through `asyncio.to_thread`, so the
    caller is routinely multi-threaded. Forking there duplicates only the
    calling thread and leaves any lock held elsewhere permanently locked.
    """
    monkeypatch.setattr(search.os, "name", "posix")

    monkeypatch.setattr(search.threading, "active_count", lambda: 1)
    assert search._isolated_start_method() == "fork"

    monkeypatch.setattr(search.threading, "active_count", lambda: 4)
    assert search._isolated_start_method() == "spawn"


def test_start_method_is_spawn_on_windows(monkeypatch) -> None:
    monkeypatch.setattr(search.os, "name", "nt")
    monkeypatch.setattr(search.threading, "active_count", lambda: 1)
    assert search._isolated_start_method() == "spawn"
