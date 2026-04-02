"""Tests for Pattern 2: Persistent REPL Sessions."""

from __future__ import annotations

import pytest

from chemconsensus.tools.persistent_repl import REPLManager, REPLSession


class TestREPLSession:
    @pytest.mark.asyncio
    async def test_basic_execution(self):
        session = REPLSession("test_basic")
        await session.start()
        try:
            result = await session.execute("print('hello world')")
            assert result.stdout.strip() == "hello world"
            assert not result.is_error
        finally:
            await session.shutdown()

    @pytest.mark.asyncio
    async def test_state_persistence(self):
        session = REPLSession("test_persist")
        await session.start()
        try:
            await session.execute("x = 42")
            result = await session.execute("print(x * 2)")
            assert result.stdout.strip() == "84"
        finally:
            await session.shutdown()

    @pytest.mark.asyncio
    async def test_error_handling(self):
        session = REPLSession("test_error")
        await session.start()
        try:
            result = await session.execute("1/0")
            assert result.is_error
            assert "ZeroDivisionError" in result.stderr
        finally:
            await session.shutdown()

    @pytest.mark.asyncio
    async def test_multiline_code(self):
        session = REPLSession("test_multi")
        await session.start()
        try:
            code = "for i in range(3):\n    print(i)"
            result = await session.execute(code)
            assert result.stdout.strip() == "0\n1\n2"
        finally:
            await session.shutdown()

    @pytest.mark.asyncio
    async def test_timeout(self):
        session = REPLSession("test_timeout")
        await session.start()
        try:
            result = await session.execute("import time; time.sleep(10)", timeout=0.5)
            assert result.is_error
            assert "timed out" in result.stderr.lower()
        finally:
            await session.shutdown()


class TestREPLManager:
    @pytest.mark.asyncio
    async def test_get_or_create(self):
        mgr = REPLManager(max_sessions=3)
        try:
            s1 = await mgr.get_or_create("session_a")
            s2 = await mgr.get_or_create("session_a")
            assert s1 is s2  # Same session
        finally:
            await mgr.shutdown_all()

    @pytest.mark.asyncio
    async def test_max_sessions_eviction(self):
        mgr = REPLManager(max_sessions=2)
        try:
            await mgr.get_or_create("s1")
            await mgr.get_or_create("s2")
            await mgr.get_or_create("s3")  # Should evict s1
            sessions = mgr.list_sessions()
            names = [s["name"] for s in sessions]
            assert "s1" not in names
            assert "s3" in names
        finally:
            await mgr.shutdown_all()

    @pytest.mark.asyncio
    async def test_shutdown_all(self):
        mgr = REPLManager()
        await mgr.get_or_create("s1")
        await mgr.get_or_create("s2")
        await mgr.shutdown_all()
        assert mgr.list_sessions() == []
