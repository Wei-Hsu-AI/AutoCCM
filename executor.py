import os
import subprocess
import sys
import tempfile
import textwrap
import time

from config import (
    DEFAULT_JF_LOCK_WAIT_SEC,
    DEFAULT_JF_TEST_TIMEOUT_SEC,
    JF_LOCK_DIR,
)
from typing import Any
from utils import remove_file_if_exists


def _acquire_lock(lock_dir: str, max_wait: float) -> bool:
    deadline = time.time() + max_wait
    backoff = 0.02
    while True:
        try:
            os.mkdir(lock_dir)
            return True
        except FileExistsError:
            if time.time() > deadline:
                return False
            time.sleep(backoff)
            backoff = min(0.5, backoff * 1.5)


def _release_lock(lock_dir: str) -> None:
    try:
        os.rmdir(lock_dir)
    except Exception:
        pass


def _build_jf_test_code(test_input: Any, expected_return: Any) -> str:
    """
    依據 JFData 的 input 與 expected_return 自動組裝 check(fn) 測試程式碼。
    會依目標函式簽名自動判斷位置參數 / 關鍵字參數 / 單一參數呼叫，並容許浮點數誤差。
    """
    return textwrap.dedent(f"""
        import inspect
        import math

        _TEST_INPUT = {test_input!r}
        _EXPECTED_RETURN = {expected_return!r}


        def _invoke_target(fn, test_input):
            sig = inspect.signature(fn)
            params = list(sig.parameters.values())
            has_var_pos = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
            param_names = {{p.name for p in params}}

            if isinstance(test_input, dict):
                if has_var_kw or (test_input and set(test_input.keys()).issubset(param_names)):
                    return fn(**test_input)
                return fn(test_input)

            if isinstance(test_input, tuple):
                if has_var_pos or len(params) == len(test_input):
                    return fn(*test_input)
                return fn(test_input)

            if isinstance(test_input, list):
                if has_var_pos or (len(params) > 1 and len(params) == len(test_input)):
                    return fn(*test_input)
                return fn(test_input)

            return fn(test_input)


        def _is_equal(actual, expected):
            if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
                if isinstance(actual, bool) or isinstance(expected, bool):
                    return actual == expected and type(actual) is type(expected)
                return math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-9)
            return actual == expected


        def check(fn):
            actual = _invoke_target(fn, _TEST_INPUT)
            assert _is_equal(actual, _EXPECTED_RETURN), (
                f"Input: {{_TEST_INPUT!r}} | Expected: {{_EXPECTED_RETURN!r}} | Got: {{actual!r}}"
            )
    """)


def run_jf_test(
    code_str: str,
    test_input: Any,
    expected_return: Any,
    timeout_sec: int = DEFAULT_JF_TEST_TIMEOUT_SEC,
    func_name: str = "run",
    lock_dir: str = JF_LOCK_DIR,
    lock_wait_sec: float = DEFAULT_JF_LOCK_WAIT_SEC,
) -> dict:
    """
    透過子程序執行 Join Function 測試，並以全域目錄鎖確保單機互斥執行。
    回傳統一字典格式：
    {
        "success": bool,
        "error_type": "runtime_error" | "misleading_behavior" | None,
        "error": str | None,
    }
    """
    temp_path = None
    out_path = None
    err_path = None

    if not _acquire_lock(lock_dir, lock_wait_sec):
        return {
            "success": False,
            "error_type": "runtime_error",
            "error": "Test failed (RUNTIME_ERROR): Lock wait timeout",
        }

    try:
        test_code = _build_jf_test_code(test_input, expected_return)
        harness = textwrap.dedent(f"""
            import traceback
            if __name__ == '__main__':
                try:
                    check({func_name})
                    print("__TEST_PASS__")
                except AssertionError:
                    print("__ASSERTION_ERROR__")
                    traceback.print_exc()
                except Exception as e:
                    print("__RUNTIME_ERROR__")
                    print("Exception:", type(e).__name__, str(e))
                    traceback.print_exc()
        """)

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
            encoding="utf-8",
        ) as f:
            temp_path = f.name
            f.write(test_code + "\n")
            f.write(code_str + "\n")
            f.write(harness)

        out_fd, out_path = tempfile.mkstemp(suffix=".out")
        err_fd, err_path = tempfile.mkstemp(suffix=".err")
        os.close(out_fd)
        os.close(err_fd)

        with open(out_path, "wb") as out_f, open(err_path, "wb") as err_f:
            subprocess.run(
                [sys.executable, temp_path],
                stdout=out_f,
                stderr=err_f,
                timeout=timeout_sec,
                close_fds=True,
            )

        with open(out_path, "rb") as f:
            stdout = f.read().decode("utf-8", errors="replace")
        with open(err_path, "rb") as f:
            stderr = f.read().decode("utf-8", errors="replace")

        combined_output = (stdout + ("\n" + stderr if stderr else "")).strip()

        if "__TEST_PASS__" in combined_output:
            return {
                "success": True,
                "error_type": None,
                "error": None,
            }
        if "__ASSERTION_ERROR__" in combined_output:
            return {
                "success": False,
                "error_type": "misleading_behavior",
                "error": f"Test failed (ASSERTION_ERROR):\n{combined_output}",
            }
        return {
            "success": False,
            "error_type": "runtime_error",
            "error": f"Test failed (RUNTIME_ERROR):\n{combined_output}",
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error_type": "runtime_error",
            "error": "Test failed (RUNTIME_ERROR): Code execution exceeded timeout",
        }
    finally:
        for path in (temp_path, out_path, err_path):
            if path:
                try:
                    remove_file_if_exists(path)
                except Exception:
                    pass
        _release_lock(lock_dir)
