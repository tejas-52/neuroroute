"""Code execution adapter: runs Python from a model answer in a separate, limited process.

Limits: isolated interpreter (-I), empty temp working directory, minimal environment,
CPU-time and memory limits (POSIX), wall-clock timeout, output truncated, and no network:
a separate network namespace (`unshare -rn`, Linux) where available, plus a socket guard
prepended to the code everywhere else.
This is a demo-grade sandbox, not a security boundary: run the API in a container
(docker-compose) when executing untrusted code.
"""
from __future__ import annotations

import asyncio
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile

from app.core.data_services import ToolResult

_BLOCK_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S | re.I)


def extract_code(text: str) -> str | None:
    blocks = _BLOCK_RE.findall(text)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks)
    # unfenced code (some models omit the ``` fences): from the first line that starts a Python definition
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"^(def |class |import |from \w+ import |async def )", ln)), None)
    if start is None:
        return None
    code = "\n".join(lines[start:]).strip()
    return code if "\n" in code else None


# Prepended to every snippet. A determined snippet could get round it (e.g. via _socket), which is
# why the namespace below is the real boundary; the guard covers machines without one.
_NET_GUARD = (
    "import socket as _s\n"
    "class _NoNetSocket(_s.socket):\n"
    "    def connect(self, *a, **k):\n"
    "        raise OSError('network access is disabled in the NeuroRoute code sandbox')\n"
    "    connect_ex = connect\n"
    "_s.socket = _NoNetSocket\n"
    "del _s, _NoNetSocket\n"
)


@functools.lru_cache(maxsize=1)
def _netns_prefix() -> tuple[str, ...]:
    """`unshare -rn` gives the child an empty network namespace (no interfaces but loopback)."""
    exe = shutil.which("unshare")
    if not exe or not sys.platform.startswith("linux"):
        return ()
    try:
        ok = subprocess.run([exe, "-rn", "true"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    return (exe, "-rn") if ok else ()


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
            f.write(code if _netns_prefix() else _NET_GUARD + code)
        env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "HOME": tmp}
        proc = await asyncio.create_subprocess_exec(
            *_netns_prefix(), sys.executable, "-I", path, cwd=tmp, env=env,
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
                      detail={"returncode": proc.returncode, "has_tests": has_tests, "lines": code.count("\n") + 1,
                              "network_isolation": "namespace" if _netns_prefix() else "socket guard"})
