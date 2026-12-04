"""Code execution adapter: runs Python from a model answer in a separate, limited process.

Limits: isolated interpreter (-I), empty temp working directory, minimal environment,
CPU-time and memory limits (POSIX), wall-clock timeout, output truncated.
This is a demo-grade sandbox, not a security boundary: run the API in a container
(docker-compose) when executing untrusted code.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile

from app.core.data_services import ToolResult

_BLOCK_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S | re.I)


def extract_code(text: str) -> str | None:
    blocks = _BLOCK_RE.findall(text)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks)
    return None


def _limits() -> None:  # runs in the child before exec (POSIX only)
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))
    except Exception:  # noqa: BLE001
        pass


async def run_python(code: str, timeout_s: float = 8.0) -> ToolResult:
    with tempfile.TemporaryDirectory(prefix="nr-exec-") as tmp:
        path = os.path.join(tmp, "snippet.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "HOME": tmp}
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", path, cwd=tmp, env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            preexec_fn=_limits if os.name == "posix" else None,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return ToolResult(ok=True, tool="code_exec", output="timed out", value=False,
                              detail={"returncode": None, "timeout_s": timeout_s})
    stdout, stderr = out.decode(errors="replace")[-2000:], err.decode(errors="replace")[-2000:]
    passed = proc.returncode == 0
    has_tests = bool(re.search(r"\bassert\b|unittest|pytest", code))
    return ToolResult(ok=True, tool="code_exec", value=passed,
                      output=(stdout or "") + (("\nSTDERR:\n" + stderr) if stderr else ""),
                      detail={"returncode": proc.returncode, "has_tests": has_tests, "lines": code.count("\n") + 1})
