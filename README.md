## 安裝與設定

### 1. 安裝依賴套件

使用 `requirements.txt` 安裝。

### 2. 環境變數設定 (.env)

在專案根目錄建立 `.env` 檔案，並填入你的 API Key 與模型端點：

```ini
# Llama / Ollama 設定
OLLAMA_URL=http://localhost:11434/api/generate
OLLAMA_API_KEY=your_ollama_key

# Qwen 設定
QWEN_URL=[https://dashscope.aliyuncs.com/compatible-mode/v1](https://dashscope.aliyuncs.com/compatible-mode/v1)
QWEN_API_KEY=your_qwen_key

# GPT 設定
GPT_API_KEY=your_openai_key
```

## join function 生成與自動修復流程

以下範例展示了 join function 的核心工作流：**生成程式碼** -> **偵測錯誤** -> **針對錯誤類型進行修復**。

```python
from AutoCCM import AutoCCM, CodeDefect

def main():
    agent = AutoCCM(model="llama")

    task_prompt = "[Insert Your Task Prompt Here]"
    test_code = "[Insert Your Test Code Here]"

    messages = [{"role": "user", "content": task_prompt}]

    print("--- Initial Generation ---")
    gen_result = agent.generate_code(messages)

    max_retries = 3

    for attempt in range(1, max_retries + 1):
        print(f"--- Round {attempt} ---")

        error = None
        is_correct = False

        if not gen_result.is_success:
            print(f"Generation Failed (Syntax Error): {gen_result.error.defect_type}")
            error = gen_result.error
        else:
            print(f"Generated Code Length: {len(gen_result.func_code)}")

            is_correct, error = agent.test_jf_code(
                code_str=gen_result.func_code,
                test_str=test_code,
                timeout_sec=5
            )

        if is_correct:
            print("Test Passed! Code is correct.")
            break

        print(f"Validation Failed. Type: {error.defect_type}")

        repair_instruction = ""
        if error.defect_type == "runtime_error":
            repair_instruction = f"[Insert Your Runtime Error Prompt Here]:\n{error.description}"

        elif error.defect_type == "misleading_behavior":
            repair_instruction = f"[Insert Your Logic/Assertion Error Prompt Here]:\n{error.description}"

        elif error.defect_type == "syntax_error":
            repair_instruction = f"[Insert Your Syntax Error Prompt Here]:\n{error.description}"

        messages.append({"role": "assistant", "content": gen_result.raw_output})
        messages.append({"role": "user", "content": repair_instruction})

        print("Attempting Repair...")
        gen_result = agent.generate_code(messages)
        current_code = gen_result.func_code

    else:
        print("Max retries reached. Repair failed.")

if __name__ == "__main__":
    main()
```

---

### `AutoCCM`

- `__init__(model: str)`: 初始化 Agent。支援 `"llama"`, `"llama_8b"`, `"qwen"`, `"gpt"`。
- `generate_code(messages: list) -> GenerationResult`:
    - 輸入標準 Chat 格式的 list。
    - 回傳包含原始輸出、提取後的程式碼、Token 統計的結果物件。

### `GenerationResult` (Dataclass)

- `raw_output`: LLM 的完整回應字串。
- `func_code`: 經過 AST 解析與提取的純 Python 函式程式碼。
- `input_tokens` / `output_tokens`: Token 使用量。

### `CodeDefect` (Dataclass)

- `defect_type`:
    - `"syntax_error"`: Python 語法錯誤，無法解析。
    - `"runtime_error"`: 執行期間崩潰 (Exception) 或超時 (Timeout)。
    - `"misleading_behavior"`: 程式碼可執行，但結果錯誤 (Assertion Error)。
- `description`: 完整的錯誤 Traceback 或 Assertion 訊息。

### `test_code` 格式說明

`test_code` 字串必須是一個獨立的可執行驗證腳本。AutoCCM 在執行測試時，會將這段程式碼與 LLM 生成的目標函式合併執行。

**格式要求：**

1.  **入口點 (Entry Point)**：必須定義一個名為 `check(candidate)` 的函式。
2.  **驗證邏輯**：在 `check` 函式內部，呼叫 `candidate` 並驗證其回傳值。
3.  **斷言 (Assertions)**：使用 `assert` 語句來定義正確行為。

**範例：**

```python
def check(candidate):
    assert candidate([1, 2, 3]) == 6, "Failed on [1, 2, 3]"
        assert candidate([]) == 0, "Failed on empty list"
```
