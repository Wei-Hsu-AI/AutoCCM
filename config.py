import os
import re
import tempfile

# 基礎資料根目錄，可透過環境變數覆寫
BASE_DATA_DIR = os.getenv("IOTTALK_SUBSYSTEM_DATA_DIR", "data")

# 各階段資料目錄
SEARCH_DATA_DIR = os.path.join(BASE_DATA_DIR, "search")
GEN_DATA_DIR = os.path.join(BASE_DATA_DIR, "gen")
JF_DATA_DIR = os.path.join(BASE_DATA_DIR, "jf")

# 預設測試感測器資料路徑
DEFAULT_SENSOR_DATA_PATH = os.getenv(
    "SENSOR_DATA_PATH",
    os.path.join("sensors", "sensor_data_odf.json"),
)

# 預設模型名稱
DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.1")

# Search 檔案名稱常數
CODE_SEARCH_FILENAME = "code_search.json"
SPEC_SEARCH_FILENAME = "spec_search.json"
SEARCH_ERROR_FILENAME = "search_error.txt"

# Gen / Fix 檔案名稱常數
JF_TEST_RESULT_FILENAME = "test_result.json"
GEN_FILENAME = "gen.json"
PARSER_FILENAME = "parser.json"
CODE_FILENAME = "code.py"
HISTORY_FILENAME = "history.json"
GEN_ERROR_FILENAME = "generation_error.txt"
FIX_ERROR_FILENAME = "fix_error.txt"

# Join Function 沙盒測試設定
JF_LOCK_DIR = os.getenv(
    "JF_LOCK_DIR",
    os.path.join(tempfile.gettempdir(), "auto_ccm_global_lock.lockdir"),
)
DEFAULT_JF_LOCK_WAIT_SEC = 60.0
DEFAULT_JF_TEST_TIMEOUT_SEC = 10


def _sanitize_dirname(name: str) -> str:
    """清理資料夾名稱，避免路徑分隔符或非法字元造成目錄結構異常。"""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("資料夾名稱不可為空字串")
    return re.sub(r'[<>:"/\\|?*]+', "_", cleaned)


def get_jf_dir(jf_name: str) -> str:
    """取得 Join Function 的資料夾路徑（依 jf_name 分類）。"""
    return os.path.join(JF_DATA_DIR, _sanitize_dirname(jf_name))


def get_search_dir(df_instance: str) -> str:
    """取得 search 階段的資料夾路徑（依 df_instance 分類）。"""
    return os.path.join(SEARCH_DATA_DIR, _sanitize_dirname(df_instance))


def get_gen_dir(df_name: str) -> str:
    """取得 gen / fix 階段的資料夾路徑（依 df_name 分類）。"""
    return os.path.join(GEN_DATA_DIR, _sanitize_dirname(df_name))
