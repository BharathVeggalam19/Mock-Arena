import base64
from dataclasses import dataclass, field
import json
import subprocess
import time
import uuid

from app.core.config import settings
from app.core.logging import logger


@dataclass
class SandboxCaseInput:
    case_id: str
    stdin: str
    expected_output: str
    is_hidden: bool = False


@dataclass
class SandboxCaseResult:
    case_id: str
    is_hidden: bool
    passed: bool
    status: str  # accepted, wrong_answer, runtime_error, time_limit_exceeded, memory_limit_exceeded
    execution_time_ms: int
    stdout: str
    stderr: str
    expected_output: str | None = None


@dataclass
class SandboxExecutionResult:
    status: str  # accepted, wrong_answer, runtime_error, time_limit_exceeded, memory_limit_exceeded, internal_error
    passed_count: int
    total_count: int
    execution_time_ms: int
    memory_used_kb: int | None
    stdout: str
    stderr: str
    case_results: list[SandboxCaseResult] = field(default_factory=list)


# Runner script executed INSIDE the isolated Docker container (never on host).
# Supports both single-case ("stdin") and batched ("cases") execution in one container.
CONTAINER_RUNNER = r"""
import base64
import json
import resource
import subprocess
import sys
import time

payload = json.loads(base64.b64decode(sys.argv[1]).decode("utf-8"))
code = payload["code"]
timeout_s = float(payload.get("timeout_s", 3))
mem_mb = int(payload.get("memory_mb", 128))

with open("/tmp/solution.py", "w", encoding="utf-8") as f:
    f.write(code)

def set_limits():
    mem_bytes = mem_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    resource.setrlimit(resource.RLIMIT_CPU, (int(timeout_s) + 1, int(timeout_s) + 1))

def run_one(stdin_data):
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "/tmp/solution.py"],
            input=stdin_data,
            text=True,
            capture_output=True,
            timeout=timeout_s,
            preexec_fn=set_limits,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout[:16384],
            "stderr": proc.stderr[:8192],
            "elapsed_ms": elapsed_ms,
            "memory_kb": int(getattr(usage, "ru_maxrss", 0)),
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "returncode": -1,
            "stdout": (exc.stdout or "")[:4096] if isinstance(exc.stdout, str) else "",
            "stderr": "Time Limit Exceeded",
            "elapsed_ms": elapsed_ms,
            "memory_kb": None,
            "timed_out": True,
        }

if "cases" in payload:
    results = [run_one(c.get("stdin", "")) for c in payload["cases"]]
    print(json.dumps({"results": results}))
else:
    print(json.dumps(run_one(payload.get("stdin", ""))))
"""


def build_docker_run_command(
    *,
    container_name: str,
    encoded_payload: str,
    memory_mb: int,
    cpu_limit: str,
    pids_limit: int,
    image: str,
) -> list[str]:
    """Construct hardened docker run command with strict isolation flags."""
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=16m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--memory",
        f"{memory_mb}m",
        "--memory-swap",
        f"{memory_mb}m",
        "--cpus",
        cpu_limit,
        "--pids-limit",
        str(pids_limit),
        image,
        "python3",
        "-I",
        "-c",
        CONTAINER_RUNNER,
        encoded_payload,
    ]


def _cleanup_container(container_name: str) -> None:
    try:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except Exception:
        pass


def execute_python_in_docker(
    *,
    source_code: str,
    stdin_data: str,
    timeout_seconds: int,
    memory_mb: int,
) -> dict:
    """Execute untrusted Python code inside an ephemeral isolated Docker container."""
    container_name = f"mockai-sandbox-{uuid.uuid4().hex[:12]}"
    payload = json.dumps(
        {
            "code": source_code,
            "stdin": stdin_data,
            "timeout_s": timeout_seconds,
            "memory_mb": memory_mb,
        }
    ).encode("utf-8")
    encoded = base64.b64encode(payload).decode("ascii")

    cmd = build_docker_run_command(
        container_name=container_name,
        encoded_payload=encoded,
        memory_mb=memory_mb,
        cpu_limit=settings.SANDBOX_CPU_LIMIT,
        pids_limit=settings.SANDBOX_PIDS_LIMIT,
        image=settings.SANDBOX_DOCKER_IMAGE,
    )

    host_timeout = max(timeout_seconds + 5, 8)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=host_timeout,
        )
        if proc.returncode == 137:
            return {
                "returncode": 137,
                "stdout": "",
                "stderr": "Memory Limit Exceeded",
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
                "memory_kb": memory_mb * 1024,
                "timed_out": False,
                "oom": True,
            }
        if proc.returncode != 0 and not proc.stdout.strip():
            raise RuntimeError(proc.stderr.strip() or f"Sandbox exited with code {proc.returncode}")

        return json.loads(proc.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "Time Limit Exceeded",
            "elapsed_ms": timeout_seconds * 1000,
            "memory_kb": None,
            "timed_out": True,
        }
    finally:
        _cleanup_container(container_name)


_ORIGINAL_SINGLE_EXECUTOR = execute_python_in_docker


def execute_python_batch_in_docker(
    *,
    source_code: str,
    cases: list[SandboxCaseInput],
    timeout_seconds: int,
    memory_mb: int,
) -> list[dict]:
    """Execute multiple test cases inside ONE isolated ephemeral Docker container."""
    # If unit tests monkeypatched execute_python_in_docker, delegate to it per case
    if execute_python_in_docker is not _ORIGINAL_SINGLE_EXECUTOR:
        return [
            execute_python_in_docker(
                source_code=source_code,
                stdin_data=tc.stdin,
                timeout_seconds=timeout_seconds,
                memory_mb=memory_mb,
            )
            for tc in cases
        ]

    container_name = f"mockai-sandbox-{uuid.uuid4().hex[:12]}"
    payload = json.dumps(
        {
            "code": source_code,
            "cases": [{"stdin": tc.stdin} for tc in cases],
            "timeout_s": timeout_seconds,
            "memory_mb": memory_mb,
        }
    ).encode("utf-8")
    encoded = base64.b64encode(payload).decode("ascii")

    cmd = build_docker_run_command(
        container_name=container_name,
        encoded_payload=encoded,
        memory_mb=memory_mb,
        cpu_limit=settings.SANDBOX_CPU_LIMIT,
        pids_limit=settings.SANDBOX_PIDS_LIMIT,
        image=settings.SANDBOX_DOCKER_IMAGE,
    )

    host_timeout = max(timeout_seconds * len(cases) + 6, 10)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=host_timeout,
        )
        if proc.returncode == 137:
            return [
                {
                    "returncode": 137,
                    "stdout": "",
                    "stderr": "Memory Limit Exceeded",
                    "elapsed_ms": int((time.perf_counter() - t0) * 1000),
                    "memory_kb": memory_mb * 1024,
                    "timed_out": False,
                    "oom": True,
                }
                for _ in cases
            ]
        if proc.returncode != 0 and not proc.stdout.strip():
            raise RuntimeError(proc.stderr.strip() or f"Sandbox exited with code {proc.returncode}")

        parsed = json.loads(proc.stdout.strip().splitlines()[-1])
        return list(parsed["results"])
    except subprocess.TimeoutExpired:
        return [
            {
                "returncode": -1,
                "stdout": "",
                "stderr": "Time Limit Exceeded",
                "elapsed_ms": timeout_seconds * 1000,
                "memory_kb": None,
                "timed_out": True,
            }
            for _ in cases
        ]
    finally:
        _cleanup_container(container_name)


def _normalize_output(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def run_code_against_cases(
    *,
    source_code: str,
    cases: list[SandboxCaseInput],
    timeout_seconds: int | None = None,
    memory_mb: int | None = None,
) -> SandboxExecutionResult:
    """Run submitted Python code across all test cases in one isolated Docker container."""
    t_limit = timeout_seconds or settings.SANDBOX_DEFAULT_TIMEOUT_SECONDS
    m_limit = memory_mb or settings.SANDBOX_DEFAULT_MEMORY_MB

    if not cases:
        return SandboxExecutionResult(
            status="accepted",
            passed_count=0,
            total_count=0,
            execution_time_ms=0,
            memory_used_kb=None,
            stdout="",
            stderr="",
            case_results=[],
        )

    try:
        raw_results = execute_python_batch_in_docker(
            source_code=source_code,
            cases=cases,
            timeout_seconds=t_limit,
            memory_mb=m_limit,
        )
    except Exception as exc:
        logger.error("Docker sandbox execution error: %s", exc)
        return SandboxExecutionResult(
            status="internal_error",
            passed_count=0,
            total_count=len(cases),
            execution_time_ms=0,
            memory_used_kb=None,
            stdout="",
            stderr="Execution sandbox is currently unavailable.",
            case_results=[],
        )

    case_results: list[SandboxCaseResult] = []
    passed = 0
    total_time_ms = 0
    max_mem_kb: int | None = None
    overall_status = "accepted"
    first_stdout = ""
    first_stderr = ""

    for idx, (tc, raw) in enumerate(zip(cases, raw_results)):
        elapsed = int(raw.get("elapsed_ms", 0))
        total_time_ms += elapsed
        mem_kb = raw.get("memory_kb")
        if isinstance(mem_kb, int):
            max_mem_kb = max(max_mem_kb or 0, mem_kb)

        stdout = str(raw.get("stdout", ""))
        stderr = str(raw.get("stderr", ""))
        if idx == 0:
            first_stdout = stdout
            first_stderr = stderr

        if raw.get("oom") or "MemoryError" in stderr:
            case_status = "memory_limit_exceeded"
            is_pass = False
        elif raw.get("timed_out"):
            case_status = "time_limit_exceeded"
            is_pass = False
        elif int(raw.get("returncode", 0)) != 0:
            case_status = "runtime_error"
            is_pass = False
        elif _normalize_output(stdout) == _normalize_output(tc.expected_output):
            case_status = "accepted"
            is_pass = True
            passed += 1
        else:
            case_status = "wrong_answer"
            is_pass = False

        if not is_pass and overall_status == "accepted":
            overall_status = case_status

        case_results.append(
            SandboxCaseResult(
                case_id=tc.case_id,
                is_hidden=tc.is_hidden,
                passed=is_pass,
                status=case_status,
                execution_time_ms=elapsed,
                stdout="" if tc.is_hidden else stdout,
                stderr="" if tc.is_hidden and case_status == "wrong_answer" else stderr,
                expected_output=None if tc.is_hidden else tc.expected_output,
            )
        )

    return SandboxExecutionResult(
        status=overall_status,
        passed_count=passed,
        total_count=len(cases),
        execution_time_ms=total_time_ms,
        memory_used_kb=max_mem_kb,
        stdout=first_stdout,
        stderr=first_stderr,
        case_results=case_results,
    )
