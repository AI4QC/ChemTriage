import asyncio
import os
from pathlib import Path

import pytest

from chemconsensus.tools.sandbox_manager import SandboxManager, SandboxError


@pytest.fixture
def sandbox_manager():
    # Assumes tests config root_dir behavior safely
    manager = SandboxManager()
    yield manager


@pytest.mark.asyncio
async def test_sandbox_lifecycle(sandbox_manager):
    """Test full create -> run -> teardown lifecycle."""
    test_slug = "test-sandbox-lifecycle"
    
    # 1. Ensure clean slate
    await sandbox_manager.teardown_sandbox(test_slug)
    
    try:
        # 2. Create sandbox
        sandbox_path_str = await sandbox_manager.create_sandbox(test_slug)
        sandbox_path = Path(sandbox_path_str)
        
        assert sandbox_path.exists(), "Git worktree directory should be created"
        
        # 3. Verify execution environment
        # We assert that DATABASE_URL is successfully overridden to a local sqlite file
        # and NOT the default postgres DB configuration.
        cmd = "python3 -c \"import os; print(os.environ.get('DATABASE_URL'))\""
        
        result = await sandbox_manager.run_sandbox_script(test_slug, cmd)
        
        assert result["exit_code"] == 0
        output = result["stdout"].strip()
        assert "sqlite:///" in output
        assert ".temp_sandbox_db.sqlite" in output
        
        # 4. Verify CWD isolation
        pwd_cmd = "pwd"
        result2 = await sandbox_manager.run_sandbox_script(test_slug, pwd_cmd)
        assert result2["exit_code"] == 0
        assert str(sandbox_path) in result2["stdout"]
        
    finally:
        # 5. Teardown
        await sandbox_manager.teardown_sandbox(test_slug)
        assert not sandbox_path.exists(), "Git worktree directory should be removed"


@pytest.mark.asyncio
async def test_sandbox_timeout(sandbox_manager):
    """Test that rogue infinite loops are terminated."""
    test_slug = "test-sandbox-timeout"
    await sandbox_manager.teardown_sandbox(test_slug)
    
    try:
        await sandbox_manager.create_sandbox(test_slug)
        
        # Run a 10s sleep, but timeout is 1s
        with pytest.raises(SandboxError, match="timed out"):
            await sandbox_manager.run_sandbox_script(test_slug, "sleep 10", timeout_seconds=1)
            
    finally:
        await sandbox_manager.teardown_sandbox(test_slug)
