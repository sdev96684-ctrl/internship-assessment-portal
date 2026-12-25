"""Isolated code execution sandbox abstraction (Docker-based, swappable for Judge0)."""

import base64
import logging
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ExecutionResult:
    """Normalized result from executing candidate code in an isolated sandbox."""

    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool = False
    status: str = "OK"  # OK, RUNTIME_ERROR, TIMEOUT, SANDBOX_UNAVAILABLE


class SandboxRunner(ABC):
    """Abstract runner interface so Docker can be swapped for Judge0 later."""

    @abstractmethod
    def run_python(
        self,
        code: str,
        stdin_data: str,
        time_limit_seconds: int = 5,
        memory_limit_mb: int = 256,
    ) -> ExecutionResult:
        """Execute Python code in an isolated environment with resource limits."""

    def run_sql(
        self,
        sql_query: str,
        setup_sql: str,
        time_limit_seconds: int = 5,
        memory_limit_mb: int = 256,
    ) -> ExecutionResult:
        """Execute a SQL query against an in-memory SQLite database inside the sandbox."""
        # Wrap SQL execution in Python's stdlib sqlite3 so it runs inside the same
        # isolated container without needing an external SQL server.
        wrapper_code = (
            "import json, sqlite3, sys\n"
            "payload = json.loads(sys.stdin.read())\n"
            "conn = sqlite3.connect(':memory:')\n"
            "conn.executescript(payload['setup_sql'])\n"
            "cur = conn.cursor()\n"
            "cur.execute(payload['sql_query'])\n"
            "rows = cur.fetchall()\n"
            "for row in rows:\n"
            "    print(','.join(str(col) for col in row))\n"
        )
        import json as _json

        stdin_payload = _json.dumps({"setup_sql": setup_sql, "sql_query": sql_query})
        return self.run_python(
            code=wrapper_code,
            stdin_data=stdin_payload,
            time_limit_seconds=time_limit_seconds,
            memory_limit_mb=memory_limit_mb,
        )


class DockerSandboxRunner(SandboxRunner):
    """Runs candidate Python code inside a locked-down, networkless Docker container."""

    def __init__(
        self,
        image: str = "portal-python-sandbox:latest",
        dotnet_image: str = "portal-dotnet-sandbox:latest",
    ):
        self.image = image
        self.dotnet_image = dotnet_image

    def run_csharp(
        self,
        code: str,
        stdin_data: str,
        compile_timeout_seconds: int = 20,
        time_limit_seconds: int = 5,
        memory_limit_mb: int = 512,
    ) -> ExecutionResult:
        """Compile and run C# code offline inside the locked-down .NET 8 Docker sandbox."""
        encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
        shell_cmd = (
            "set -e; "
            "cp -r /opt/template /tmp/work/app; "
            f"printf '%s' '{encoded}' | base64 -d > /tmp/work/app/Program.cs; "
            "dotnet build /tmp/work/app/SandboxApp.csproj --no-restore -c Release --nologo -o /tmp/work/out >/tmp/work/build.log 2>&1 || "
            "{ cat /tmp/work/build.log >&2; exit 2; }; "
            "exec dotnet /tmp/work/out/SandboxApp.dll"
        )
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--memory",
            f"{memory_limit_mb}m",
            "--cpus",
            "1.0",
            "--pids-limit",
            "128",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,size=32m,uid=10001,gid=10001,mode=1777",
            "--tmpfs",
            "/tmp/work:rw,exec,nosuid,size=128m,uid=10001,gid=10001,mode=0755",
            "-e",
            "DOTNET_CLI_HOME=/opt/dotnet_home",
            "-e",
            "NUGET_PACKAGES=/opt/nuget",
            "-e",
            "HOME=/opt/dotnet_home",
            "-e",
            "DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1",
            "-e",
            "DOTNET_NOLOGO=1",
            "-e",
            "DOTNET_CLI_TELEMETRY_OPTOUT=1",
            "-e",
            "DOTNET_GENERATE_ASPNET_CERTIFICATE=false",
            "--entrypoint",
            "/bin/sh",
            self.dotnet_image,
            "-c",
            shell_cmd,
        ]
        try:
            proc = subprocess.run(
                cmd,
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=compile_timeout_seconds + time_limit_seconds + 5,
            )
        except FileNotFoundError:
            return ExecutionResult(
                stdout="",
                stderr="Docker sandbox is not installed on this server.",
                exit_code=-1,
                status="SANDBOX_UNAVAILABLE",
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                stdout="",
                stderr=f"C# execution timed out after {compile_timeout_seconds + time_limit_seconds}s.",
                exit_code=-1,
                timed_out=True,
                status="TIMEOUT",
            )

        if proc.returncode != 0:
            if "Cannot connect to the Docker daemon" in proc.stderr or "dockerDesktop" in proc.stderr:
                return ExecutionResult(
                    stdout="",
                    stderr="Docker daemon is not running.",
                    exit_code=proc.returncode,
                    status="SANDBOX_UNAVAILABLE",
                )
            # Sanitize container path prefix so host/internal layout is not leaked
            safe_err = proc.stderr.replace("/tmp/work/app/", "").strip()
            return ExecutionResult(
                stdout=proc.stdout.strip(),
                stderr=safe_err,
                exit_code=proc.returncode,
                status="COMPILE_ERROR" if proc.returncode == 2 else "RUNTIME_ERROR",
            )
        return ExecutionResult(
            stdout=proc.stdout.strip(),
            stderr=proc.stderr.strip(),
            exit_code=0,
            status="OK",
        )

    def run_python(
        self,
        code: str,
        stdin_data: str,
        time_limit_seconds: int = 5,
        memory_limit_mb: int = 256,
    ) -> ExecutionResult:
        # Base64-encode code so stdin remains dedicated to test case input.
        encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
        bootstrap = (
            "import base64; "
            f"exec(compile(base64.b64decode('{encoded}').decode('utf-8'), '<submission>', 'exec'), {{'__name__': '__main__'}})"
        )

        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "--memory",
            f"{memory_limit_mb}m",
            "--cpus",
            "0.5",
            "--pids-limit",
            "64",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            self.image,
            "python3",
            "-I",
            "-c",
            bootstrap,
        ]

        try:
            proc = subprocess.run(
                cmd,
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=time_limit_seconds + 2,  # small buffer for container startup
            )
        except FileNotFoundError:
            logger.error("Docker CLI not found on host.")
            return ExecutionResult(
                stdout="",
                stderr="Docker sandbox is not installed on this server.",
                exit_code=-1,
                status="SANDBOX_UNAVAILABLE",
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                stdout="",
                stderr=f"Execution timed out after {time_limit_seconds} seconds.",
                exit_code=-1,
                timed_out=True,
                status="TIMEOUT",
            )

        if proc.returncode != 0:
            # Docker daemon unreachable returns exit code 125 or daemon error message.
            if "Cannot connect to the Docker daemon" in proc.stderr or "dockerDesktop" in proc.stderr:
                return ExecutionResult(
                    stdout="",
                    stderr="Docker daemon is not running.",
                    exit_code=proc.returncode,
                    status="SANDBOX_UNAVAILABLE",
                )
            return ExecutionResult(
                stdout=proc.stdout.strip(),
                stderr=proc.stderr.strip(),
                exit_code=proc.returncode,
                status="RUNTIME_ERROR",
            )

        return ExecutionResult(
            stdout=proc.stdout.strip(),
            stderr=proc.stderr.strip(),
            exit_code=0,
            status="OK",
        )


class HttpSandboxRunner(SandboxRunner):
    """Delegates sandboxed execution to a separate sandbox-runner microservice over HTTP."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def run_python(
        self,
        code: str,
        stdin_data: str,
        time_limit_seconds: int = 5,
        memory_limit_mb: int = 256,
    ) -> ExecutionResult:
        import httpx

        try:
            with httpx.Client(timeout=float(time_limit_seconds) + 5.0) as client:
                resp = client.post(
                    f"{self.base_url}/execute",
                    json={
                        "code": code,
                        "stdin_data": stdin_data,
                        "time_limit_seconds": time_limit_seconds,
                        "memory_limit_mb": memory_limit_mb,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return ExecutionResult(
                    stdout=data.get("stdout", ""),
                    stderr=data.get("stderr", ""),
                    exit_code=int(data.get("exit_code", 0)),
                    timed_out=bool(data.get("timed_out", False)),
                    status=data.get("status", "OK"),
                )
        except Exception as exc:
            logger.error("Sandbox runner service unreachable at %s: %s", self.base_url, exc)
            return ExecutionResult(
                stdout="",
                stderr="Sandbox runner service is unavailable.",
                exit_code=-1,
                status="SANDBOX_UNAVAILABLE",
            )


def get_sandbox_runner() -> SandboxRunner:
    """Factory returning HTTP-delegated runner in Docker or local Docker CLI runner."""
    from app.config import get_settings

    settings = get_settings()
    if settings.sandbox_runner_url:
        return HttpSandboxRunner(settings.sandbox_runner_url)
    return DockerSandboxRunner()
