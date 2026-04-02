"""Persistent REPL Sessions (P3-B).

Borrowed from AI assistant's ``ShellCommand`` and ``LocalShellTask``
patterns: long-lived Python interpreter processes that retain state
across multiple ``execute()`` calls, enabling exploratory chemistry
computation (RDKit molecule caching, iterative descriptor computation).

Usage::

    manager = REPLManager(max_sessions=5)
    session = await manager.get_or_create("rdkit_workspace")
    result = await session.execute("from rdkit import Chem; mol = Chem.MolFromSmiles('CCO')")
    result = await session.execute("print(Chem.MolToSmiles(mol))")  # mol persists
    await manager.shutdown_all()
"""

from __future__ import annotations

import asyncio
import logging
import textwrap
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class REPLResult:
    """Result of a REPL execution."""
    stdout: str
    stderr: str
    execution_time_s: float
    is_error: bool
    return_code: int = 0


class REPLSession:
    """A persistent Python REPL subprocess.

    The subprocess runs a simple read-eval-print loop via stdin/stdout,
    using sentinel markers to delimit output boundaries.
    """

    _SENTINEL = "__CHEMCONSENSUS_REPL_DONE__"
    _ERROR_SENTINEL = "__CHEMCONSENSUS_REPL_ERROR__"

    def __init__(self, session_id: str, timeout_idle: float = 300.0) -> None:
        self.session_id = session_id
        self.timeout_idle = timeout_idle
        self._process: asyncio.subprocess.Process | None = None
        self._last_activity: float = time.monotonic()
        self._alive = False

    async def start(self) -> None:
        """Start the Python subprocess."""
        bootstrap = textwrap.dedent(f"""\
            import sys, traceback
            SENTINEL = "{self._SENTINEL}"
            ERROR_SENTINEL = "{self._ERROR_SENTINEL}"
            while True:
                try:
                    code = []
                    for line in sys.stdin:
                        line = line.rstrip("\\n")
                        if line == SENTINEL:
                            break
                        code.append(line)
                    if not code:
                        continue
                    source = "\\n".join(code)
                    try:
                        exec(compile(source, "<repl>", "exec"))
                    except SystemExit:
                        break
                    except Exception:
                        traceback.print_exc()
                        print(ERROR_SENTINEL, file=sys.stderr)
                    sys.stdout.flush()
                    sys.stderr.flush()
                    print(SENTINEL)
                    sys.stdout.flush()
                except EOFError:
                    break
        """)
        self._process = await asyncio.create_subprocess_exec(
            "python3", "-u", "-c", bootstrap,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._alive = True
        self._last_activity = time.monotonic()

    async def execute(self, code: str, timeout: float = 30.0) -> REPLResult:
        """Execute code in the persistent REPL."""
        if not self._alive or self._process is None:
            await self.start()

        assert self._process is not None
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        assert self._process.stderr is not None

        start = time.monotonic()
        self._last_activity = start

        # Send code followed by sentinel
        payload = code + "\n" + self._SENTINEL + "\n"
        self._process.stdin.write(payload.encode())
        await self._process.stdin.drain()

        # Read stdout until sentinel line
        stdout_lines: list[str] = []
        try:
            while True:
                line = await asyncio.wait_for(
                    self._process.stdout.readline(), timeout=timeout
                )
                decoded = line.decode().rstrip("\n")
                if decoded == self._SENTINEL:
                    break
                stdout_lines.append(decoded)
        except asyncio.TimeoutError:
            return REPLResult(
                stdout="\n".join(stdout_lines),
                stderr="Execution timed out",
                execution_time_s=time.monotonic() - start,
                is_error=True,
                return_code=-1,
            )

        # Drain any stderr (non-blocking)
        stderr_text = ""
        try:
            stderr_data = await asyncio.wait_for(
                self._process.stderr.read(4096), timeout=0.1
            )
            stderr_text = stderr_data.decode()
        except asyncio.TimeoutError:
            pass

        is_error = self._ERROR_SENTINEL in stderr_text
        stderr_text = stderr_text.replace(self._ERROR_SENTINEL, "").strip()

        return REPLResult(
            stdout="\n".join(stdout_lines),
            stderr=stderr_text,
            execution_time_s=time.monotonic() - start,
            is_error=is_error,
        )

    async def inject_stdin(self, data: str) -> None:
        """Inject raw data into the subprocess stdin."""
        if self._process and self._process.stdin:
            self._process.stdin.write(data.encode())
            await self._process.stdin.drain()

    def is_alive(self) -> bool:
        if not self._process:
            return False
        return self._process.returncode is None

    def is_idle_expired(self) -> bool:
        return (time.monotonic() - self._last_activity) > self.timeout_idle

    async def shutdown(self) -> None:
        """Gracefully shut down the REPL subprocess."""
        if self._process and self._process.returncode is None:
            try:
                self._process.stdin.write(b"raise SystemExit(0)\n" + f"{self._SENTINEL}\n".encode())
                await self._process.stdin.drain()
                await asyncio.wait_for(self._process.wait(), timeout=5.0)
            except Exception:
                self._process.kill()
        self._alive = False


class REPLManager:
    """Manages named REPL sessions with auto-cleanup.

    Based on AI assistant's task management patterns — sessions persist
    across consensus rounds via ``StateContext``.
    """

    def __init__(self, max_sessions: int = 5) -> None:
        self.max_sessions = max_sessions
        self._sessions: dict[str, REPLSession] = {}

    async def get_or_create(self, name: str, timeout_idle: float = 300.0) -> REPLSession:
        """Get an existing session or create a new one."""
        if name in self._sessions and self._sessions[name].is_alive():
            return self._sessions[name]

        # Evict expired sessions
        await self._evict_expired()

        # Evict oldest if at capacity
        if len(self._sessions) >= self.max_sessions:
            oldest_name = next(iter(self._sessions))
            await self._sessions[oldest_name].shutdown()
            del self._sessions[oldest_name]

        session = REPLSession(session_id=name, timeout_idle=timeout_idle)
        await session.start()
        self._sessions[name] = session
        return session

    def list_sessions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "alive": session.is_alive(),
                "idle_expired": session.is_idle_expired(),
            }
            for name, session in self._sessions.items()
        ]

    async def shutdown_all(self) -> None:
        """Shut down all REPL sessions."""
        for session in self._sessions.values():
            await session.shutdown()
        self._sessions.clear()

    async def _evict_expired(self) -> None:
        expired = [n for n, s in self._sessions.items() if s.is_idle_expired() or not s.is_alive()]
        for name in expired:
            await self._sessions[name].shutdown()
            del self._sessions[name]
