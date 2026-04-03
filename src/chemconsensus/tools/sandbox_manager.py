import asyncio
import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

from chemconsensus.tools.risk_classifier import ToolRiskClassifier
from chemconsensus.tools.tool_hooks import get_hook_registry

logger = logging.getLogger(__name__)

class SandboxError(Exception):
    """Exception raised by the Sandbox Execution mechanism."""
    pass

class SandboxManager:
    """
    Manages isolated Git worktree sandboxes for agents to run potentially
    unsafe code (e.g., dynamically generated crawler adapters) without
    polluting the primary workspace or the production databases.
    """

    def __init__(self, root_dir: Path | None = None, approval_gate: Optional[Any] = None):
        if root_dir is None:
            # Predict ChemConsensus root assuming this is inside src/chemconsensus/tools/
            self.root_dir = Path(__file__).resolve().parent.parent.parent.parent
        else:
            self.root_dir = Path(root_dir).resolve()

        self.sandboxes_dir = self.root_dir / ".chemconsensus" / "sandboxes"

        # P2-A: Optional tool approval gate for pre-execution safety checks
        self._approval_gate = approval_gate
        self._risk_classifier = ToolRiskClassifier()

        # P3-D: Precision patcher for safe file edits within sandboxes
        from chemconsensus.tools.precision_patcher import PrecisionPatcher
        self.patcher = PrecisionPatcher()

    def _get_sandbox_path(self, task_slug: str) -> Path:
        """Returns the absolute path to a specific sandbox worktree."""
        # Sanitize slug
        safe_slug = "".join(c for c in task_slug if c.isalnum() or c in ("-", "_"))
        if not safe_slug:
            raise SandboxError("Invalid task_slug provided.")
        return self.sandboxes_dir / safe_slug

    async def create_sandbox(self, task_slug: str) -> str:
        """
        Creates a new git worktree for the given task.
        """
        self.sandboxes_dir.mkdir(parents=True, exist_ok=True)
        sandbox_path = self._get_sandbox_path(task_slug)
        
        if sandbox_path.exists():
            raise SandboxError(f"Sandbox '{task_slug}' already exists at {sandbox_path}")

        branch_name = f"sandbox/{task_slug}"
        
        # We run 'git worktree add -B <branch> <path>'
        # -B forces branch creation and reset if it maliciously or accidentally exists
        cmd = ["git", "worktree", "add", "-B", branch_name, str(sandbox_path)]
        
        # Use asyncio subprocess to avoid blocking event loop
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(self.root_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        
        stdout, stderr = await proc.communicate()
        
        if proc.returncode != 0:
            err_msg = stderr.decode('utf-8').strip()
            raise SandboxError(f"Failed to create git worktree: {err_msg}")
            
        return str(sandbox_path)

    async def run_sandbox_script(
        self, 
        task_slug: str, 
        command: str, 
        timeout_seconds: int = 30
    ) -> dict[str, str | int]:
        """
        Executes a shell command (or python script) explicitly strictly bound
        to the isolated sandbox directory, shielding standard variables.
        """
        sandbox_path = self._get_sandbox_path(task_slug)
        if not sandbox_path.exists():
            raise SandboxError(f"Sandbox '{task_slug}' does not exist.")

        # P2-A: Pre-execution approval gate check
        if self._approval_gate is not None:
            risk_level = self._risk_classifier.classify_sandbox_command(command)
            decision = await self._approval_gate.check(
                "sandbox_run", risk_level, {"command": command, "task_slug": task_slug},
            )
            if not decision.allowed:
                raise SandboxError(f"Tool approval denied: {decision.reason}")

        # Pre-execution hooks
        hook_registry = get_hook_registry()
        pre_result = await hook_registry.run_pre_hooks(
            "sandbox_run", {"command": command, "task_slug": task_slug},
        )
        if pre_result.blocked:
            raise SandboxError(f"Pre-hook blocked execution: {pre_result.reason}")

        # Completely isolate the execution environment.
        # Ensure that no production DATABASE_URL or sensitive secrets leak via env.
        env = os.environ.copy()
        
        # Inject DUMMY safe-execution database for environment isolation.
        # This prevents the Agent's code from executing `db.drop_all()` on the main pipeline DB.
        db_path = sandbox_path / ".temp_sandbox_db.sqlite"
        env["DATABASE_URL"] = f"sqlite:///{db_path}"
        
        # Override plugins directory to force local test mapping
        env["PLUGINS_CRAWLERS_DIR"] = str(sandbox_path / "plugins" / "crawlers")

        try:
            # We use create_subprocess_shell to allow piping/chaining if the agent uses it
            proc = await asyncio.create_subprocess_shell(
                command,
                cwd=str(sandbox_path),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            # Bound execution by safety timeout
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(),
                timeout=timeout_seconds
            )
            
            result = {
                "exit_code": proc.returncode if proc.returncode is not None else -1,
                "stdout": stdout.decode("utf-8"),
                "stderr": stderr.decode("utf-8"),
                "sandbox_db_injected": env["DATABASE_URL"]
            }

            # Post-execution hooks
            await hook_registry.run_post_hooks(
                "sandbox_run",
                {"command": command, "task_slug": task_slug},
                tool_output=result,
            )

            return result

        except asyncio.TimeoutError:
            # P3-A: Use ProcessTreeKiller for robust child process cleanup
            try:
                from chemconsensus.consensus.process_governor import ProcessTreeKiller
                killer = ProcessTreeKiller(grace_period_s=2.0)
                await killer.kill_tree(proc.pid)
            except Exception:
                # Fallback to basic terminate
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
            # Notify post-hooks of timeout for audit trail
            try:
                await hook_registry.run_post_hooks(
                    "sandbox_run",
                    {"command": command, "task_slug": task_slug},
                    tool_output={"error": "timeout", "timeout_seconds": timeout_seconds},
                )
            except Exception:
                pass
            raise SandboxError(f"Execution timed out after {timeout_seconds}s")
        except Exception as e:
            # Notify post-hooks of failure for audit trail
            try:
                await hook_registry.run_post_hooks(
                    "sandbox_run",
                    {"command": command, "task_slug": task_slug},
                    tool_output={"error": str(e)},
                )
            except Exception:
                pass
            raise SandboxError(f"Shell execution failed: {str(e)}")

    async def teardown_sandbox(self, task_slug: str, force: bool = True) -> None:
        """
        Removes the git worktree and deletes the branch.
        """
        sandbox_path = self._get_sandbox_path(task_slug)
        if not sandbox_path.exists():
            return

        cmd = ["git", "worktree", "remove"]
        if force:
            cmd.append("--force")
        cmd.append(str(sandbox_path))

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(self.root_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        
        stdout, stderr = await proc.communicate()
        
        if proc.returncode != 0:
            # If git worktree remove fails, forcefully rm -rf the directory
            shutil.rmtree(str(sandbox_path), ignore_errors=True)
            logger.warning(f"Git worktree remove failed, forcefully deleted dir: {sandbox_path}")

        # Delete the underlying temporary branch
        branch_name = f"sandbox/{task_slug}"
        cleanup_proc = await asyncio.create_subprocess_exec(
            "git", "branch", "-D", branch_name,
            cwd=str(self.root_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        await cleanup_proc.communicate()

    # ── P3-D: Semantic file patching within sandboxes ──────────────

    def patch_file(
        self,
        task_slug: str,
        file_name: str,
        old_string: str,
        new_string: str,
        *,
        fuzzy: bool = True,
    ) -> Any:
        """Apply a precision text patch to a file within a sandbox.

        Uses PrecisionPatcher for fuzzy matching instead of full file rewrites.
        """
        sandbox_path = self._get_sandbox_path(task_slug)
        if not sandbox_path.exists():
            raise SandboxError(f"Sandbox '{task_slug}' does not exist.")
        target = sandbox_path / file_name
        if not target.exists():
            raise SandboxError(f"File '{file_name}' not found in sandbox '{task_slug}'.")
        return self.patcher.patch_text(target, old_string, new_string, fuzzy=fuzzy)

    def patch_json(self, task_slug: str, file_name: str, json_path: str, new_value: Any) -> Any:
        """Apply a JSON path patch to a file within a sandbox."""
        sandbox_path = self._get_sandbox_path(task_slug)
        if not sandbox_path.exists():
            raise SandboxError(f"Sandbox '{task_slug}' does not exist.")
        target = sandbox_path / file_name
        if not target.exists():
            raise SandboxError(f"File '{file_name}' not found in sandbox '{task_slug}'.")
        return self.patcher.patch_json(target, json_path, new_value)
