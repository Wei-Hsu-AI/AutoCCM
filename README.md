# IoTtalk Code Generation Subsystem

本專案為 **IoTtalk 系統的後端程式碼生成子系統**（目前專注於核心 Service 層），透過大型語言模型（LLM）自動化完成以下兩大流程：

1. **Device Feature（IDF / ODF）**：搜尋硬體規格或範例程式碼網址 → 生成可執行的 Python 函式與相依套件資訊 → 依據執行錯誤進行多輪自動修正。
2. **Join Function（JF）**：依據輸入輸出規格生成資料處理函式 → 於隔離子程序沙盒中自動執行邏輯測試 → 依據 `runtime_error` 或 `misleading_behavior` 進行針對性修正。

---

## 目錄結構與模組說明

```text
.
├── config.py          # 集中管理資料路徑、檔名常數、環境變數與沙盒測試設定
├── models.py          # 資料模型定義（IDFData, ODFData, Param, JFData, LLMResponse, LLMAction）
├── llm_client.py      # LLM 抽象基底類別 (BaseLLMClient)、OpenAIClient 實作與工廠函式
├── prompts.py         # 各階段 Prompt 樣板與結構化輸出 JSON Schema
├── prompt_builder.py  # 純函式 Prompt 與多輪修正對話 (messages) 組裝器
├── parsers.py         # LLM 輸出解析、URL 萃取與 Python AST 語法驗證／清理
├── storage.py         # 檔案持久化、快取讀寫與 history.json 歷程管理
├── executor.py        # Join Function 隔離子程序沙盒測試執行器（含全域鎖與逾時控制）
├── services.py        # 核心業務流程編排與 LLM Client 依賴注入入口
└── utils.py           # 通用 JSON / 文字檔案讀寫與感測器資料載入工具
```

---

## 環境需求與安裝

- **Python**：建議 3.10 以上（使用 `X | Y` 型別註記）
- **必要套件**：
    ```bash
    pip install openai
    ```

### 環境變數設定

| 環境變數                     | 必填 | 預設值                                   | 說明                                          |
| :--------------------------- | :--: | :--------------------------------------- | :-------------------------------------------- |
| `OPENAI_API_KEY`             |  是  | -                                        | OpenAI API 金鑰（使用 `OpenAIClient` 時必填） |
| `OPENAI_MODEL`               |  否  | `gpt-5.1`                                | 預設使用的 OpenAI 模型名稱                    |
| `IOTTALK_SUBSYSTEM_DATA_DIR` |  否  | `data`                                   | 所有搜尋、生成與修正紀錄的根目錄              |
| `JF_LOCK_DIR`                |  否  | `<tempdir>/auto_ccm_global_lock.lockdir` | Join Function 沙盒測試的全域互斥鎖目錄        |

---

## 資料與紀錄檔案架構

所有持久化檔案皆由 `config.py` 與 `storage.py` 統一管理，預設存放於 `data/` 目錄下：

```text
data/
├── search/                               # 依 df_instance 分類（支援快取）
│   └── <df_instance>/
│       ├── code_search.json              # Code Search 結果
│       ├── spec_search.json              # Spec Search 結果（Code Search 無結果時產生）
│       └── search_error.txt              # 搜尋階段發生錯誤時記錄
│
├── gen/                                  # 依 df_name 分類（支援快取；fix 成功會覆蓋最新檔）
│   └── <df_name>/
│       ├── code.py                       # 最新版可執行程式碼
│       ├── gen.json                      # 最新版 LLM 生成原始回應
│       ├── parser.json                   # 最新版結構化解析結果（套件、缺漏連線資訊、摘要）
│       ├── history.json                  # 完整 gen + fix 多輪歷程（供 fix 組裝對話）
│       ├── generation_error.txt          # 生成失敗時記錄
│       └── fix_error.txt                 # 修正失敗時記錄
│
└── jf/                                   # 依 jf_name 分類（無快取；fix 成功會覆蓋最新檔）
    └── <jf_name>/
        ├── code.py                       # 最新版 Join Function 程式碼
        ├── gen.json                      # 最新版 LLM 生成原始回應
        ├── history.json                  # 完整 gen + fix 多輪歷程（含 error_type 與 error_msg）
        ├── test_result.json              # 最近一次 test_join_function 的測試結果
        ├── generation_error.txt          # 生成失敗時記錄
        └── fix_error.txt                 # 修正失敗時記錄
```

---

## 快速開始與使用範例

### 1. 初始化並注入 LLM Client

系統採用依賴注入設計，未來 Server 啟動時只需初始化並注入一次模型實例：

```python
from llm_client import create_llm_client
from services import init_llm_client

llm_client = create_llm_client(provider="openai", model="gpt-5.1")
init_llm_client(llm_client)
```

> 若單次呼叫需要臨時切換模型或撰寫單元測試，所有 service 函式皆支援傳入 `llm_client=...` 覆寫全域實例。

---

### 2. Device Feature 流程（Search → Generate → Fix）

```python
from models import IDFData, Param
from services import (
    fix_device_code,
    generate_device_code,
    search_device_urls,
)

# 建立裝置特徵資料（ODF 則使用 ODFData 並提供 description）
sensor_data = IDFData(
    df_instance="TempSensor-01",
    df_name="Get_Temperature",
    env="Python 3.11, requests",
    params=[
        Param(data_type="float", range="[0, 100]", unit="C"),
    ],
)

# 1. 搜尋參考網址（use_cache=True 優先讀快取；False 則重搜並覆蓋快取）
search_res = search_device_urls(sensor_data, use_cache=True)
urls_str = str(search_res["url_list"])

# 2. 生成裝置程式碼（未提供 spec_file 時自動啟用網路搜尋；提供時改用檔案搜尋）
gen_res = generate_device_code(
    data=sensor_data,
    urls=urls_str,
    spec_file=None,
    use_cache=False,
)

# 3. 若外部執行生成的程式碼發生錯誤，傳入錯誤訊息進行修正
if gen_res["success"]:
    fix_res = fix_device_code(
        data=sensor_data,
        error_msg="KeyError: 'temperature'",
    )
    print(f"Fix 次數: {fix_res['fix_count']}, 成功: {fix_res['success']}")
```

---

### 3. Join Function 流程（Generate → Test → Fix）

```python
from models import JFData
from services import (
    fix_join_function,
    generate_join_function,
    test_join_function,
)

jf_data = JFData(
    jf_name="Avg_Calculator",
    parameter_description="a (float), b (float)",
    behavior_description="Return the average of a and b rounded to 2 decimal places.",
    input=(10, 20),
    expected_return=15.0,
)

# 1. 生成 Join Function
gen_res = generate_join_function(jf_data)

# 2. 依 JFData 的 input 與 expected_return 自動組裝測試並於沙盒執行
test_res = test_join_function(jf_data)

# 3. 若測試失敗，自動讀取 test_result.json 判斷錯誤類型並修正：
#    - runtime_error       -> 使用 P_M_Template
#    - misleading_behavior -> 使用 P_M_Template_misleading_behavior
if not test_res["success"]:
    fix_res = fix_join_function(jf_data)
    if fix_res["success"]:
        retest_res = test_join_function(jf_data)
        print("重測結果:", retest_res)
```

---

## 擴充其他 LLM 模型

若未來要新增 OpenAI 以外的模型（例如 Gemini、Claude 或地端模型），只需完成以下兩步驟：

1. 在 `llm_client.py` 中繼承 `BaseLLMClient`，實作 `generate()` 方法並回傳統一的 `LLMResponse` 物件：

```python
from llm_client import BaseLLMClient
from models import LLMResponse


class CustomLLMClient(BaseLLMClient):
    def generate(
        self,
        messages: list[dict],
        spec_file: str | None = None,
        json_schema: dict | None = None,
    ) -> LLMResponse:
        # 實作對應 API 呼叫邏輯
        return LLMResponse(
            prompt=self._extract_last_user_prompt(messages),
            output="...",
            actions=[],
            generation_time_seconds=0,
            usage={},
        )
```

2. 在 `create_llm_client()` 工廠函式中註冊新的 `provider` 名稱，即可於 Server 初始化時無痛切換。
