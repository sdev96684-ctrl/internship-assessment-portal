"""Isolated HTTP microservice that owns Docker socket access for code execution."""

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.services.sandbox import DockerSandboxRunner

app = FastAPI(title="Portal Sandbox Runner")
_runner = DockerSandboxRunner()


class SandboxExecuteRequest(BaseModel):
    code: str = Field(..., max_length=50000)
    stdin_data: str = Field(default="", max_length=50000)
    time_limit_seconds: int = Field(default=5, ge=1, le=30)
    memory_limit_mb: int = Field(default=256, ge=64, le=1024)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/execute")
def execute(payload: SandboxExecuteRequest) -> dict:
    res = _runner.run_python(
        code=payload.code,
        stdin_data=payload.stdin_data,
        time_limit_seconds=payload.time_limit_seconds,
        memory_limit_mb=payload.memory_limit_mb,
    )
    return {
        "stdout": res.stdout,
        "stderr": res.stderr,
        "exit_code": res.exit_code,
        "timed_out": res.timed_out,
        "status": res.status,
    }
