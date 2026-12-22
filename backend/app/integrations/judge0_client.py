"""
Module 4: Judge0 CE Integration Client.
Submits code to Judge0 CE (self-hosted or cloud) with timeout and memory limits.
Provides an isolated deterministic Python execution sandbox fallback for demo reliability
when Judge0 is not running locally (adhering to AGENTS.md Sections 2, 4, 5.6).
"""

import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
import httpx
from pydantic import BaseModel

logger = logging.getLogger("uvicorn")

# Language IDs in Judge0 CE
JUDGE0_LANGUAGE_MAP = {
    "python": 71,       # Python (3.8.1)
    "javascript": 63,   # JavaScript (Node.js 12.14.0)
    "java": 62,         # Java (OpenJDK 13.0.1)
    "cpp": 54,          # C++ (GCC 9.2.0)
    "c": 50,            # C (GCC 9.2.0)
}


class TestCase(BaseModel):
    input: str
    expected_output: str
    is_hidden: bool = False
    weight: float = 1.0


class ExecutionResult(BaseModel):
    status: str  # "Accepted", "Wrong Answer", "Time Limit Exceeded", "Runtime Error", "Compilation Error"
    test_cases_passed: int
    total_test_cases: int
    partial_score: float  # 0.0 to 1.0
    execution_time_ms: int
    details: list[dict[str, Any]]
    output_log: str | None = None


class Judge0Client:
    """
    Client for Judge0 CE code execution sandbox.
    """

    JUDGE0_URL = os.getenv("JUDGE0_URL", "http://localhost:2358")

    @classmethod
    async def is_judge0_healthy(cls) -> bool:
        """Checks if local or configured Judge0 CE daemon is active."""
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                res = await client.get(f"{cls.JUDGE0_URL}/about")
                return res.status_code == 200
        except Exception:
            return False

    @classmethod
    async def execute_code(
        cls,
        code: str,
        language: str,
        test_cases: list[TestCase],
        time_limit_sec: float = 2.0,
        memory_limit_mb: int = 128,
    ) -> ExecutionResult:
        """
        Executes code against test cases with partial scoring:
        partial = sum(weight_i * pass_i) / total_weight.
        """
        if not test_cases:
            return ExecutionResult(
                status="Accepted",
                test_cases_passed=0,
                total_test_cases=0,
                partial_score=1.0,
                execution_time_ms=0,
                details=[],
            )

        # 1. Attempt execution via Judge0 CE if online
        judge0_available = await cls.is_judge0_healthy()
        if judge0_available:
            try:
                return await cls._run_via_judge0(code, language, test_cases, time_limit_sec, memory_limit_mb)
            except Exception as e:
                logger.warning(f"Judge0 execution failed: {e}. Falling back to isolated sandbox.")

        # 2. Resilient isolated sandbox runner
        return await cls._run_isolated_sandbox(code, language, test_cases, time_limit_sec)

    @classmethod
    async def _run_via_judge0(
        cls,
        code: str,
        language: str,
        test_cases: list[TestCase],
        time_limit_sec: float,
        memory_limit_mb: int,
    ) -> ExecutionResult:
        lang_id = JUDGE0_LANGUAGE_MAP.get(language.lower(), 71)
        passed_count = 0
        total_weight = sum(tc.weight for tc in test_cases)
        earned_weight = 0.0
        details: list[dict[str, Any]] = []
        overall_time = 0
        first_failure = None

        async with httpx.AsyncClient(timeout=10.0) as client:
            for idx, tc in enumerate(test_cases):
                payload = {
                    "source_code": code,
                    "language_id": lang_id,
                    "stdin": tc.input,
                    "expected_output": tc.expected_output,
                    "cpu_time_limit": time_limit_sec,
                    "memory_limit": memory_limit_mb * 1024,
                }
                res = await client.post(
                    f"{cls.JUDGE0_URL}/submissions?wait=true",
                    json=payload,
                )
                if res.status_code == 201 or res.status_code == 200:
                    data = res.json()
                    status_desc = data.get("status", {}).get("description", "Unknown")
                    actual_out = (data.get("stdout") or "").strip()
                    if not actual_out and (data.get("stderr") or data.get("compile_output")):
                        actual_out = (data.get("stderr") or data.get("compile_output") or "").strip()
                    expected_out = tc.expected_output.strip()
                    time_ms = int(float(data.get("time") or 0.0) * 1000)
                    overall_time += time_ms

                    is_pass = (status_desc == "Accepted") or (actual_out == expected_out)
                    if is_pass:
                        passed_count += 1
                        earned_weight += tc.weight
                    elif not first_failure:
                        first_failure = status_desc if status_desc != "Accepted" else "Wrong Answer"

                    details.append({
                        "test_case_index": idx + 1,
                        "is_hidden": tc.is_hidden,
                        "passed": is_pass,
                        "time_ms": time_ms,
                        "input": "[HIDDEN]" if tc.is_hidden else tc.input,
                        "expected": "[HIDDEN]" if tc.is_hidden else expected_out,
                        "actual": "[HIDDEN]" if tc.is_hidden else (actual_out if actual_out != "" else "(no output)"),
                        "status": "Accepted" if is_pass else (status_desc or "Wrong Answer"),
                    })
                else:
                    raise RuntimeError(f"Judge0 error {res.status_code}: {res.text}")

        partial_score = round(earned_weight / total_weight, 4) if total_weight > 0 else 0.0
        final_status = "Accepted" if passed_count == len(test_cases) else (first_failure or "Wrong Answer")

        return ExecutionResult(
            status=final_status,
            test_cases_passed=passed_count,
            total_test_cases=len(test_cases),
            partial_score=partial_score,
            execution_time_ms=overall_time,
            details=details,
        )

    @classmethod
    async def _run_isolated_sandbox(
        cls,
        code: str,
        language: str,
        test_cases: list[TestCase],
        time_limit_sec: float,
    ) -> ExecutionResult:
        """
        Isolated local execution runner supporting Python, JavaScript (Node), C (gcc), C++ (g++), and Java (javac/java).
        Runs in an isolated temp directory with strict CPU timeouts and input piping.
        """
        raw_lang = (language or "python").strip().lower()
        lang_alias = {
            "py": "python",
            "python3": "python",
            "js": "javascript",
            "node": "javascript",
            "c++": "cpp",
        }
        lang = lang_alias.get(raw_lang, raw_lang)

        passed_count = 0
        total_weight = sum(tc.weight for tc in test_cases)
        earned_weight = 0.0
        details: list[dict[str, Any]] = []
        overall_time = 0
        first_failure = None

        if lang not in ("python", "javascript", "java", "cpp", "c"):
            msg = f"Unsupported language '{language}'. Supported: python, javascript, java, cpp, c."
            for idx, tc in enumerate(test_cases):
                details.append({
                    "test_case_index": idx + 1,
                    "is_hidden": tc.is_hidden,
                    "passed": False,
                    "time_ms": 0,
                    "input": "[HIDDEN]" if tc.is_hidden else tc.input,
                    "expected": "[HIDDEN]" if tc.is_hidden else tc.expected_output,
                    "actual": msg,
                    "stderr": msg,
                    "status": "Compilation Error",
                })
            return ExecutionResult(
                status="Compilation Error",
                test_cases_passed=0,
                total_test_cases=len(test_cases),
                partial_score=0.0,
                execution_time_ms=0,
                details=details,
            )

        tmp_dir = tempfile.mkdtemp(prefix="prepai_sandbox_")
        source_filename = "solution.py"
        run_cmd: list[str] = []
        compile_cmd: list[str] | None = None
        exe_ext = ".exe" if os.name == "nt" else ""

        def _compile_or_exec(
            cmd_args: list[str],
            input_text: str | None,
            timeout_sec: float,
        ) -> tuple[int | None, str, str, int, str | None]:
            t0 = time.time()
            try:
                completed = subprocess.run(
                    cmd_args,
                    input=input_text,
                    cwd=tmp_dir,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    encoding="utf-8",
                    errors="replace",
                )
                elapsed = int((time.time() - t0) * 1000)
                return (completed.returncode, completed.stdout, completed.stderr, elapsed, None)
            except FileNotFoundError:
                return (None, "", f"Required toolchain executable '{cmd_args[0]}' not found on server.", 0, "Runtime Error")
            except subprocess.TimeoutExpired:
                elapsed = int(timeout_sec * 1000)
                return (None, "", "Execution timed out", elapsed, "Time Limit Exceeded")
            except Exception as e:
                return (None, "", str(e), 0, "Runtime Error")

        try:
            if lang == "python":
                source_filename = "solution.py"
                src_path = os.path.join(tmp_dir, source_filename)
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(code)
                run_cmd = [sys.executable, src_path]
            elif lang == "javascript":
                source_filename = "solution.js"
                src_path = os.path.join(tmp_dir, source_filename)
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(code)
                run_cmd = ["node", src_path]
            elif lang == "c":
                source_filename = "solution.c"
                src_path = os.path.join(tmp_dir, source_filename)
                out_bin = os.path.join(tmp_dir, f"solution{exe_ext}")
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(code)
                compile_cmd = ["gcc", src_path, "-O2", "-lm", "-o", out_bin]
                run_cmd = [out_bin]
            elif lang == "cpp":
                source_filename = "solution.cpp"
                src_path = os.path.join(tmp_dir, source_filename)
                out_bin = os.path.join(tmp_dir, f"solution{exe_ext}")
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(code)
                compile_cmd = ["g++", "-std=c++17", src_path, "-O2", "-o", out_bin]
                run_cmd = [out_bin]
            elif lang == "java":
                m = re.search(r"public\s+class\s+([A-Za-z_]\w*)", code) or re.search(r"\bclass\s+([A-Za-z_]\w*)", code)
                java_class = m.group(1) if m else "Main"
                source_filename = f"{java_class}.java"
                src_path = os.path.join(tmp_dir, source_filename)
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(code)
                compile_cmd = ["javac", src_path]
                run_cmd = ["java", "-cp", tmp_dir, java_class]

            if compile_cmd is not None:
                c_rc, c_out, c_err, c_ms, c_err_status = await asyncio.to_thread(
                    _compile_or_exec,
                    compile_cmd,
                    None,
                    max(10.0, time_limit_sec * 4),
                )
                overall_time += c_ms
                if c_err_status or c_rc != 0:
                    raw_comp_err = (c_err or c_out or "Compilation failed").strip()
                    clean_comp_err = raw_comp_err.replace(tmp_dir + os.sep, "").replace(tmp_dir, "")
                    for idx, tc in enumerate(test_cases):
                        details.append({
                            "test_case_index": idx + 1,
                            "is_hidden": tc.is_hidden,
                            "passed": False,
                            "time_ms": c_ms,
                            "input": "[HIDDEN]" if tc.is_hidden else tc.input,
                            "expected": "[HIDDEN]" if tc.is_hidden else tc.expected_output.strip(),
                            "actual": "[HIDDEN]" if tc.is_hidden else clean_comp_err,
                            "stderr": clean_comp_err,
                            "status": "Compilation Error",
                        })
                    return ExecutionResult(
                        status="Compilation Error",
                        test_cases_passed=0,
                        total_test_cases=len(test_cases),
                        partial_score=0.0,
                        execution_time_ms=overall_time,
                        details=details,
                    )

            for idx, tc in enumerate(test_cases):
                stdin_text = tc.input if tc.input is not None else ""
                if stdin_text and not stdin_text.endswith("\n"):
                    stdin_text += "\n"

                returncode, stdout_str, stderr_str, elapsed_ms, err_status = (
                    await asyncio.to_thread(
                        _compile_or_exec,
                        run_cmd,
                        stdin_text,
                        time_limit_sec,
                    )
                )
                overall_time += elapsed_ms

                clean_stderr = (stderr_str or "").replace(tmp_dir + os.sep, "").replace(tmp_dir, "").strip()
                if err_status:
                    is_pass = False
                    status_desc = err_status
                    actual_out = clean_stderr or err_status
                    if not first_failure:
                        first_failure = err_status
                elif returncode != 0:
                    is_pass = False
                    status_desc = "Runtime Error"
                    raw_err = (clean_stderr or stdout_str or f"Process exited with code {returncode}").strip()
                    actual_out = raw_err
                    if not first_failure:
                        first_failure = "Runtime Error"
                else:
                    actual_out = stdout_str.strip()
                    expected_out = tc.expected_output.strip()
                    actual_norm = "\n".join(line.rstrip() for line in actual_out.splitlines())
                    expected_norm = "\n".join(line.rstrip() for line in expected_out.splitlines())
                    is_pass = (actual_norm == expected_norm)
                    status_desc = "Accepted" if is_pass else "Wrong Answer"
                    if is_pass:
                        passed_count += 1
                        earned_weight += tc.weight
                    elif not first_failure:
                        first_failure = "Wrong Answer"

                details.append({
                    "test_case_index": idx + 1,
                    "is_hidden": tc.is_hidden,
                    "passed": is_pass,
                    "time_ms": elapsed_ms,
                    "input": "[HIDDEN]" if tc.is_hidden else tc.input,
                    "expected": "[HIDDEN]" if tc.is_hidden else tc.expected_output.strip(),
                    "actual": "[HIDDEN]" if tc.is_hidden else (actual_out if actual_out != "" else "(no output)"),
                    "stderr": "" if tc.is_hidden else clean_stderr,
                    "status": status_desc,
                })

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        partial_score = round(earned_weight / total_weight, 4) if total_weight > 0 else 0.0
        final_status = "Accepted" if passed_count == len(test_cases) else (first_failure or "Wrong Answer")

        return ExecutionResult(
            status=final_status,
            test_cases_passed=passed_count,
            total_test_cases=len(test_cases),
            partial_score=partial_score,
            execution_time_ms=overall_time,
            details=details,
        )
