import os
import re
import ast
import time
import sys
import tempfile
import subprocess
import textwrap
import requests
import tiktoken
import math
import random
from typing import Literal, Tuple, Dict, Any, Union, Optional, List
from dotenv import load_dotenv
from openai import APIError, OpenAI
from transformers import AutoTokenizer

from .exceptions import AutoCCMSystemError, ModelAPIError, ConfigurationError
from .models import SimParamConfig, SimulationConfig, CodeDefect, GenerationResult


class AutoCCM:

    def __init__(
        self,
        model: Literal["llama", "llama_8b", "qwen", "gpt"] = "llama",
    ):
        """
        初始化 AutoCCM 實例，載入環境變數並建立對應的模型 Client 與 Tokenizer。

        Args:
            model (Literal): 指定使用的模型名稱，支援 "llama", "llama_8b", "qwen", "gpt"。
        """
        load_dotenv()

        self.model = model

        # Llama 設定
        self.llama_model = "llama3.3:70b"
        self.llama_8b_model = "llama3.1:8b"
        self.ollama_url = os.getenv("OLLAMA_URL")
        self.ollama_api_key = os.getenv("OLLAMA_API_KEY")

        # Qwen 設定
        self.qwen_model_name = "qwen/qwen2.5-coder-7b-instruct"
        qwen_url = os.getenv("QWEN_URL")
        qwen_api_key = os.getenv("QWEN_API_KEY")
        self.qwen_client = OpenAI(base_url=qwen_url, api_key=qwen_api_key)

        # GPT 設定
        gpt_api_key = os.getenv("GPT_API_KEY")
        self.gpt_client = OpenAI(api_key=gpt_api_key)
        self.gpt_model = "gpt-5.1"

        try:
            if self.model in ["qwen"]:
                if not qwen_url or not qwen_api_key:
                    raise ConfigurationError(
                        "Missing Qwen environment variables.")
                self.qwen_client = OpenAI(
                    base_url=qwen_url, api_key=qwen_api_key)

            if self.model in ["gpt"]:
                if not gpt_api_key:
                    raise ConfigurationError("Missing GPT API Key.")
                self.gpt_client = OpenAI(api_key=gpt_api_key)

            # 設定 Tokenizer 與呼叫方法
            if self.model == "llama":
                self.call_llm = self.call_llama
                self.active_model_name = self.llama_model
                self.encoder = AutoTokenizer.from_pretrained(
                    "NousResearch/Meta-Llama-3-8B-Instruct", use_fast=True)
            elif self.model == "llama_8b":
                self.call_llm = self.call_llama
                self.active_model_name = self.llama_8b_model
                self.encoder = AutoTokenizer.from_pretrained(
                    "NousResearch/Meta-Llama-3-8B-Instruct", use_fast=True)
            elif self.model == "qwen":
                self.call_llm = self.call_qwen
                self.active_model_name = self.qwen_model_name
                self.encoder = AutoTokenizer.from_pretrained(
                    "Qwen/Qwen2-7B-Instruct", use_fast=True)
            elif self.model == "gpt":
                self.call_llm = self.call_gpt
                self.active_model_name = self.gpt_model
                self.encoder = tiktoken.get_encoding("cl100k_base")
            else:
                raise ConfigurationError(f"Unsupported model: {self.model}")

        except Exception as e:
            if isinstance(e, ConfigurationError):
                raise
            raise AutoCCMSystemError(f"Initialization failed: {e}")

    def count_tokens(self, text: str) -> int:
        if text is None:
            return 0
        return len(self.encoder.encode(text))

    def messages_to_chatml(self, messages: list) -> str:
        """
        將標準訊息列表格式轉換為 Llama 使用的 ChatML 格式字串。

        Args:
            messages (list): 包含 role 與 content 的字典列表。

        Returns:
            str: 格式化後的 ChatML 字串。
        """
        if len(messages) == 1 and messages[0]["role"] == "user":
            return messages[0]["content"]

        parts = []
        for msg in messages:
            role = msg["role"]
            content = msg["content"]
            parts.append(f"<|{role}|>\n{content}")
        parts.append("<|assistant|>")
        return "\n".join(parts)

    def call_llama(self, messages: list) -> str:
        headers = {"Content-Type": "application/json"}
        if self.ollama_api_key:
            headers["Authorization"] = f"Bearer {self.ollama_api_key}"

        prompt = self.messages_to_chatml(messages)
        payload = {
            "model": self.active_model_name,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }
        try:
            resp = requests.post(self.ollama_url, json=payload,
                                 headers=headers, timeout=120)
            resp.raise_for_status()
            return resp.json().get("response")
        except requests.exceptions.RequestException as e:
            raise ModelAPIError(f"[Llama] Network or HTTP error: {str(e)}")
        except Exception as e:
            if isinstance(e, AutoCCMSystemError):
                raise
            raise ModelAPIError(f"[Llama] Unexpected error: {str(e)}")

    def call_qwen(self, messages: list) -> str:
        try:
            completion = self.qwen_client.chat.completions.create(
                model=self.active_model_name,
                messages=messages,
                temperature=0.01,
                top_p=0.5,
                max_tokens=4096,
                stream=False
            )
            return completion.choices[0].message.content
        except APIError as e:
            raise ModelAPIError(f"[Qwen] API returned error: {str(e)}")
        except Exception as e:
            raise ModelAPIError(f"[Qwen] Connection or client error: {str(e)}")

    def call_gpt(self, messages: list) -> str:
        try:
            completion = self.gpt_client.chat.completions.create(
                model=self.active_model_name,
                messages=messages,
                temperature=0,
                top_p=1,
                seed=123,
                stream=False
            )
            return completion.choices[0].message.content
        except APIError as e:
            raise ModelAPIError(f"[GPT] API returned error: {str(e)}")
        except Exception as e:
            raise ModelAPIError(f"[GPT] Connection or client error: {str(e)}")

    @staticmethod
    def extract_functions(content: str) -> str:
        """
        從 LLM 的原始回應中抽取 Python 函式程式碼，並驗證其語法正確性。
        會自動嘗試修補截斷的 Markdown 區塊，並使用 AST 解析過濾非函式節點。
        """

        def _extract_code_from_markdown(text: str) -> str:
            """共用的提取邏輯：優先找 python 區塊，其次找通用區塊，最後回傳原文字"""
            blocks = re.findall(r"```python(.*?)```", text, flags=re.S)
            if not blocks:
                blocks = re.findall(r"```(.*?)```", text, flags=re.S)

            if blocks:
                # 針對每個區塊分別做 dedent，避免區塊間縮排不一致
                return "\n\n".join(textwrap.dedent(b) for b in blocks)
            else:
                # 若無 markdown 標記，假設整段都是程式碼
                return textwrap.dedent(text)

        def _is_ast_parsable(text: str) -> bool:
            """利用共用的提取邏輯來驗證語法"""
            source_code = _extract_code_from_markdown(text)
            try:
                ast.parse(source_code)
                return True
            except SyntaxError:
                return False

        def _format_syntax_error(source: str, e: SyntaxError, window: int) -> str:
            lines = source.splitlines()
            total = len(lines)
            lineno = e.lineno if e.lineno else 1
            offset = e.offset if e.offset else None
            start = max(1, lineno - window)
            end = min(total, lineno + window)

            ctx = []
            for i in range(start, end + 1):
                prefix = ">>" if i == lineno else "  "
                line = lines[i - 1] if i - 1 < len(lines) else ""
                ctx.append(f"{prefix} {i:>5}: {line}")
                if i == lineno:
                    caret_space = " " * ((offset + 9) if offset else 14)
                    ctx.append(f"{caret_space}^")
            column_text = offset if offset else "N/A"
            return (
                f"Test failed (SYNTAX_ERROR):\n{e.msg}\n\n"
                f"Line: {lineno}, Column: {column_text}\nContext:\n" +
                "\n".join(ctx)
            )

        # 嘗試修補截斷的 Markdown
        if content.count("```") % 2 == 1:
            last_tick = content.rfind("```")
            for pos in range(len(content), last_tick, -1):
                trial = content[:pos] + "\n```" + content[pos:]
                if _is_ast_parsable(trial):
                    content = trial
                    break

        source = _extract_code_from_markdown(content)

        func_snippets = []
        try:
            tree = ast.parse(source)
        except SyntaxError as e:
            error_msg = _format_syntax_error(source, e, window=3)
            raise SyntaxError(error_msg)

        lines = source.splitlines()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)):
                snippet = textwrap.dedent(
                    "\n".join(lines[node.lineno - 1: node.end_lineno]))
                func_snippets.append(snippet)

        return "\n\n".join(func_snippets)

    def generate_code(self, messages: list) -> GenerationResult:
        """
        執行完整的程式碼生成流程：呼叫模型、計算時間與 Token、抽取並驗證程式碼。

        Args:
            messages (list): 傳送給模型的訊息列表。
                格式為包含字典的列表，例如：`[{"role": "user", "content": "Prompt"}]`。
        """
        start_time = time.time()
        raw_output = None

        try:
            raw_output = self.call_llm(messages)
        except ModelAPIError as e:
            # 這裡可以選擇重試邏輯，或直接讓調用者處理
            raise e
        except Exception as e:
            raise AutoCCMSystemError(
                f"Unexpected error during generation: {e}")

        elapsed_time = time.time() - start_time

        input_text = "\n".join(
            f"{m['role']}: {m['content']}" for m in messages)
        input_tokens = self.count_tokens(input_text)
        output_tokens = self.count_tokens(raw_output)

        result = GenerationResult(
            raw_output=raw_output,
            elapsed_time=elapsed_time,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

        try:
            extraction_result = self.extract_functions(raw_output)
            result.func_code = extraction_result
        except SyntaxError as e:
            result.error = CodeDefect(
                defect_type="syntax_error",
                description=str(e)
            )

        return result

    @staticmethod
    def test_jf_code(
        code_str: str,
        test_str: str,
        timeout_sec: int,
        func_name: str = "run",
    ) -> Tuple[bool, Optional[CodeDefect]]:
        """
        執行整合測試。使用全域目錄鎖確保單機互斥執行，並透過子程序執行 Python 腳本。
        根據執行結果分類錯誤類型：
        - Assertion Error -> Misleading Behavior
        - Other Exceptions/Timeout -> Runtime Error

        Args:
            code_str (str): 待測試的程式碼字串。
            test_str (str): 測試案例程式碼字串。
            timeout_sec (int): 執行逾時秒數。
            func_name (str): 測試目標函式名稱，預設為 "run"。

        Returns:
            Tuple[bool, Optional[CodeDefect]]: 
                (True, None) 表示測試通過。
                (False, CodeDefect) CodeDefect 包含錯誤類型與訊息。
        """
        temp_path = None
        out_path = None
        err_path = None
        lock_dir = os.path.join(tempfile.gettempdir(),
                                "auto_ccm_global_lock.lockdir")

        def acquire_lock(max_wait: float) -> bool:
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

        def release_lock() -> None:
            try:
                os.rmdir(lock_dir)
            except Exception:
                pass

        if not acquire_lock(60.0):
            return False, CodeDefect(defect_type="runtime_error", description="Test failed (RUNTIME_ERROR): Lock wait timeout")

        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
                temp_path = f.name

            with open(temp_path, "w", encoding="utf-8") as f:
                f.write(test_str + "\n")
                f.write(code_str + "\n")
                f.write(textwrap.dedent(f"""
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
                """))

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

            combined_output = (
                stdout + ("\n" + stderr if stderr else "")).strip()

            if "__TEST_PASS__" in combined_output:
                return True, None
            elif "__ASSERTION_ERROR__" in combined_output:
                return False, CodeDefect(
                    defect_type="misleading_behavior",
                    description=f"Test failed (ASSERTION_ERROR):\n{combined_output}"
                )
            else:
                return False, CodeDefect(
                    defect_type="runtime_error",
                    description=f"Test failed (RUNTIME_ERROR):\n{combined_output}"
                )

        except subprocess.TimeoutExpired:
            return False, CodeDefect(
                defect_type="runtime_error",
                description="Test failed (RUNTIME_ERROR): Code execution exceeded timeout"
            )
        finally:
            for p in (temp_path, out_path, err_path):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
            release_lock()

    @staticmethod
    def generate_simulation_idf_code(config: SimulationConfig) -> str:
        """
        生成模擬用的 IDF Python 函數。
        支援 '隨機分佈生成' 與 'Data Log 檔案讀取' 兩種模式。
        """

        if not config.params:
            raise ConfigurationError(
                "[Generator Error] Params list cannot be empty")

        # ==========================================
        # 模式 A: Data Log 檔案讀取模式 (支援 CSV 與 JSON)
        # ==========================================
        if config.data_log_path:
            file_ext = os.path.splitext(config.data_log_path)[1].lower()

            if file_ext == '.json':
                global_code = f"""
import json
import itertools

# Global Scope: Load JSON Log
data_rows = []
try:
    with open(r"{config.data_log_path}", "r", encoding='utf-8') as f:
        loaded_data = json.load(f)
        # 簡單驗證格式，確保是 list
        if isinstance(loaded_data, list):
            data_rows = loaded_data
        else:
            print("JSON format error: Expected a list of lists.")
except Exception as e:
    print(f"Error reading JSON file: {{e}}")
    data_rows = []

if not data_rows:
    data_rows = [[0.0] * {len(config.params)}]

data_iterator = itertools.cycle(data_rows)
"""
            # 針對一般文字檔 (CSV/TXT) 的處理邏輯
            else:
                global_code = f"""
import itertools

# Global Scope: Load Data Log
data_rows = []
try:
    with open(r"{config.data_log_path}", "r", encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"): continue
            # 自動判斷分隔符號 (逗號或空白)
            parts = line.split(',') if ',' in line else line.split()
            # 轉換為 float 儲存，長度不足補 0
            vals = [float(v) for v in parts]
            data_rows.append(vals)
except Exception as e:
    print(f"Error reading log file: {{e}}")
    # Fallback: 如果讀檔失敗，預設回傳全 0
    data_rows = [[0.0] * {len(config.params)}]

if not data_rows:
    data_rows = [[0.0] * {len(config.params)}]

# 建立循環迭代器 (Cycle Iterator)
data_iterator = itertools.cycle(data_rows)
"""

            function_body_start = "    raw_row = next(data_iterator)\n"

            param_blocks = []
            variable_names = []

            for idx, p in enumerate(config.params):
                current_var = f"val_{idx}"
                variable_names.append(current_var)

                cast_logic = f"{current_var} = int(round({current_var}))" if p.data_type == 'int' else f"{current_var} = float({current_var})"

                block = f"""
    # --- Param {idx + 1}: File Column {idx} ---
    # 安全取值: 如果檔案該行欄位不足，預設為 0
    raw_val = raw_row[{idx}] if {idx} < len(raw_row) else 0.0
    {current_var} = max({p.min_value}, min({p.max_value}, raw_val))
    {cast_logic}
"""
                param_blocks.append(block)

            return_values_str = ", ".join(variable_names)

            final_code = f"""
{global_code}

def IDF_function():
    \"\"\"
    Auto-generated Simulation Function (Data Log Mode)
    Source: {config.data_log_path}
    \"\"\"
{function_body_start}{"".join(param_blocks)}
    return {return_values_str}
"""
            return final_code.strip()

        # ==========================================
        # 模式 B: 隨機分佈生成模式
        # ==========================================

        code_blocks = []
        variable_names = []

        for idx, p in enumerate(config.params):
            if p.min_value > p.max_value:
                raise ConfigurationError(
                    f"Param[{idx}]: Min Value ({p.min_value}) > Max Value ({p.max_value}) is impossible")

            if p.variance < 0:
                raise ConfigurationError(
                    f"Param[{idx}]: Variance cannot be negative")

            if p.distribution == 'Gamma':
                if p.mean <= 0 or p.variance <= 0:
                    raise ConfigurationError(
                        f"Param[{idx}]: Gamma distribution requires Mean > 0 and Variance > 0")

            math_calc_str = ""
            if p.distribution == 'Gamma':
                beta = p.variance / p.mean
                alpha = (p.mean ** 2) / p.variance
                math_calc_str = f"random.gammavariate({alpha:.5f}, {beta:.5f})"
            elif p.distribution == 'Normal':
                sigma = math.sqrt(p.variance)
                math_calc_str = f"random.gauss({p.mean}, {sigma:.5f})"
            elif p.distribution == 'Uniform':
                width = math.sqrt(12 * p.variance)
                a = p.mean - (width / 2)
                b = p.mean + (width / 2)
                math_calc_str = f"random.uniform({a:.5f}, {b:.5f})"

            current_var = f"val_{idx}"
            variable_names.append(current_var)

            cast_logic = f"{current_var} = int(round({current_var}))" if p.data_type == 'int' else f"{current_var} = float({current_var})"

            block = f"""
    # --- Param {idx + 1}: [{p.distribution} μ={p.mean}] ---
    raw_val = {math_calc_str}
    {current_var} = max({p.min_value}, min({p.max_value}, raw_val))
    {cast_logic}
"""
            code_blocks.append(block)

        return_values_str = ", ".join(variable_names)
        seed_logic = f"random.seed({config.seed})" if config.seed is not None else ""

        return f"""
import random
{seed_logic}

def IDF_function():
    \"\"\"
    Auto-generated Simulation (Object-Oriented Config)
    \"\"\"
{"".join(code_blocks)}
    return {return_values_str}
"""
