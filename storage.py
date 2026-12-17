from datetime import datetime, timezone
import os
from typing import Literal

from config import (
    CODE_FILENAME,
    CODE_SEARCH_FILENAME,
    FIX_ERROR_FILENAME,
    GEN_ERROR_FILENAME,
    GEN_FILENAME,
    HISTORY_FILENAME,
    OUTPUT_FILENAME,
    PARSER_FILENAME,
    SEARCH_ERROR_FILENAME,
    SPEC_SEARCH_FILENAME,
    JF_TEST_RESULT_FILENAME,
    get_jf_dir,
    get_gen_dir,
    get_search_dir,
)
from utils import load_json, load_text, remove_file_if_exists, save_json, save_text

# =============================================================================
# Join Function 檔案管理（依 jf_name 分類）
# =============================================================================


def save_jf_artifacts(jf_name: str, gen_response: dict, code: str) -> None:
    """寫入並覆蓋 jf/<jf_name>/ 底下的最新 gen.json 與 code.py。"""
    folder_path = get_jf_dir(jf_name)
    save_json(os.path.join(folder_path, GEN_FILENAME), gen_response)
    save_text(os.path.join(folder_path, CODE_FILENAME), code)

    remove_file_if_exists(os.path.join(folder_path, GEN_ERROR_FILENAME))
    remove_file_if_exists(os.path.join(folder_path, FIX_ERROR_FILENAME))


def load_latest_jf_code(jf_name: str) -> str:
    """讀取 jf/<jf_name>/code.py 的最新程式碼。"""
    code_path = os.path.join(get_jf_dir(jf_name), CODE_FILENAME)
    if not os.path.exists(code_path):
        raise FileNotFoundError(f"找不到最新 Join Function 程式碼檔案: {code_path}")
    return load_text(code_path)


def load_jf_history(jf_name: str) -> list[dict]:
    """讀取 jf/<jf_name>/history.json 的完整生成與修正紀錄。"""
    history_path = os.path.join(get_jf_dir(jf_name), HISTORY_FILENAME)
    if not os.path.exists(history_path):
        return []

    data = load_json(history_path)
    if not isinstance(data, list):
        raise ValueError(f"[{history_path}] 格式錯誤，預期為 list")
    return data


def append_jf_history(
    jf_name: str,
    record_type: Literal["gen", "fix"],
    gen_response: dict,
    code: str,
    error_msg: str | None = None,
    error_type: str | None = None,
) -> dict:
    """
    將本次 JF 生成或修正結果寫入 jf/<jf_name>/history.json。
    record_type 為 "gen" 時重置為 step 0；為 "fix" 時附加並遞增 step。
    """
    history_path = os.path.join(get_jf_dir(jf_name), HISTORY_FILENAME)
    history = [] if record_type == "gen" else load_jf_history(jf_name)

    step = 0 if record_type == "gen" else len(history)
    record = {
        "step": step,
        "type": record_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "error_type": error_type,
        "error_msg": error_msg,
        "prompt": gen_response.get("prompt", ""),
        "gen_response": gen_response,
        "code": code,
    }

    history.append(record)
    save_json(history_path, history)
    return record


def save_jf_test_result(jf_name: str, test_result: dict) -> None:
    folder_path = get_jf_dir(jf_name)
    save_json(os.path.join(folder_path, JF_TEST_RESULT_FILENAME), test_result)


def load_jf_test_result(jf_name: str) -> dict | None:
    result_path = os.path.join(get_jf_dir(jf_name), JF_TEST_RESULT_FILENAME)
    if not os.path.exists(result_path):
        return None
    return load_json(result_path)


def save_jf_gen_error(jf_name: str, error_msg: str) -> None:
    folder_path = get_jf_dir(jf_name)
    save_text(os.path.join(folder_path, GEN_ERROR_FILENAME), error_msg)


def save_jf_fix_error(jf_name: str, error_msg: str) -> None:
    folder_path = get_jf_dir(jf_name)
    save_text(os.path.join(folder_path, FIX_ERROR_FILENAME), error_msg)

# =============================================================================
# Search 檔案管理（依 df_instance 分類）
# =============================================================================


def load_search_cache(df_instance: str) -> dict | None:
    """
    讀取 search/<df_instance>/ 中的快取檔案。
    若 code_search.json 與 spec_search.json 皆不存在則回傳 None。
    """
    folder_path = get_search_dir(df_instance)
    code_path = os.path.join(folder_path, CODE_SEARCH_FILENAME)
    spec_path = os.path.join(folder_path, SPEC_SEARCH_FILENAME)

    has_code = os.path.exists(code_path)
    has_spec = os.path.exists(spec_path)
    if not has_code and not has_spec:
        return None

    return {
        "code_search_response": load_json(code_path) if has_code else None,
        "spec_search_response": load_json(spec_path) if has_spec else None,
    }


def clear_search_cache(df_instance: str) -> None:
    """清除指定 df_instance 的舊搜尋紀錄，避免過期快取殘留。"""
    folder_path = get_search_dir(df_instance)
    for filename in (CODE_SEARCH_FILENAME, SPEC_SEARCH_FILENAME, SEARCH_ERROR_FILENAME):
        remove_file_if_exists(os.path.join(folder_path, filename))


def save_code_search(df_instance: str, response: dict) -> None:
    folder_path = get_search_dir(df_instance)
    save_json(os.path.join(folder_path, CODE_SEARCH_FILENAME), response)
    remove_file_if_exists(os.path.join(folder_path, SEARCH_ERROR_FILENAME))


def save_spec_search(df_instance: str, response: dict) -> None:
    folder_path = get_search_dir(df_instance)
    save_json(os.path.join(folder_path, SPEC_SEARCH_FILENAME), response)
    remove_file_if_exists(os.path.join(folder_path, SEARCH_ERROR_FILENAME))


def save_search_error(df_instance: str, error_msg: str) -> None:
    folder_path = get_search_dir(df_instance)
    save_text(os.path.join(folder_path, SEARCH_ERROR_FILENAME), error_msg)


# =============================================================================
# Gen / Fix / History 檔案管理（依 df_name 分類）
# =============================================================================

def load_gen_cache(df_name: str) -> dict | None:
    """
    讀取 gen/<df_name>/ 中的最新生成快取。
    必須同時存在 gen.json、parser.json、code.py 才視為有效快取。
    """
    folder_path = get_gen_dir(df_name)
    gen_path = os.path.join(folder_path, GEN_FILENAME)
    parser_path = os.path.join(folder_path, PARSER_FILENAME)
    code_path = os.path.join(folder_path, CODE_FILENAME)

    if not all(os.path.exists(p) for p in (gen_path, parser_path, code_path)):
        return None

    gen_response = load_json(gen_path)
    parsed_data = load_json(parser_path)
    code = load_text(code_path)

    if isinstance(parsed_data, dict):
        parsed_data["code"] = code

    return {
        "gen_response": gen_response,
        "parsed_data": parsed_data,
        "code": code,
    }


def clear_gen_cache(df_name: str) -> None:
    """重新生成前清除舊的生成檔案、history 與錯誤紀錄。"""
    folder_path = get_gen_dir(df_name)
    for filename in (
        GEN_FILENAME,
        PARSER_FILENAME,
        CODE_FILENAME,
        HISTORY_FILENAME,
        GEN_ERROR_FILENAME,
        FIX_ERROR_FILENAME,
    ):
        remove_file_if_exists(os.path.join(folder_path, filename))


def save_gen_artifacts(
    df_name: str,
    gen_response: dict,
    parsed_data: dict,
    code: str,
) -> None:
    """
    寫入並覆蓋 gen/<df_name>/ 底下的最新檔案（gen.json、parser.json、code.py）。
    初次生成與後續 fix 皆透過此函式更新至最新版本。
    """
    folder_path = get_gen_dir(df_name)
    save_json(os.path.join(folder_path, GEN_FILENAME), gen_response)
    save_json(os.path.join(folder_path, PARSER_FILENAME), parsed_data)
    save_text(os.path.join(folder_path, CODE_FILENAME), code)

    remove_file_if_exists(os.path.join(folder_path, GEN_ERROR_FILENAME))
    remove_file_if_exists(os.path.join(folder_path, FIX_ERROR_FILENAME))


def load_latest_code(df_name: str) -> str:
    """讀取 gen/<df_name>/code.py 的最新程式碼。"""
    code_path = os.path.join(get_gen_dir(df_name), CODE_FILENAME)
    if not os.path.exists(code_path):
        raise FileNotFoundError(f"找不到最新程式碼檔案: {code_path}")
    return load_text(code_path)


def load_history(df_name: str) -> list[dict]:
    """讀取 gen/<df_name>/history.json 的完整生成與修正紀錄。"""
    history_path = os.path.join(get_gen_dir(df_name), HISTORY_FILENAME)
    if not os.path.exists(history_path):
        return []

    data = load_json(history_path)
    if not isinstance(data, list):
        raise ValueError(f"[{history_path}] 格式錯誤，預期為 list")
    return data


def append_history(
    df_name: str,
    record_type: Literal["gen", "fix"],
    gen_response: dict,
    parsed_data: dict,
    code: str,
    error_msg: str | None = None,
) -> dict:
    """
    將本次生成或修正結果附加寫入 gen/<df_name>/history.json。
    若 record_type 為 "gen"，會重置歷史並從 step 0 開始記錄；
    若為 "fix"，則接續附加並自動遞增 step。
    """
    history_path = os.path.join(get_gen_dir(df_name), HISTORY_FILENAME)
    history = [] if record_type == "gen" else load_history(df_name)

    step = 0 if record_type == "gen" else len(history)
    record = {
        "step": step,
        "type": record_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "error_msg": error_msg,
        "prompt": gen_response.get("prompt", ""),
        "gen_response": gen_response,
        "parsed_data": parsed_data,
        "code": code,
    }

    history.append(record)
    save_json(history_path, history)
    return record


def save_gen_error(df_name: str, error_msg: str) -> None:
    folder_path = get_gen_dir(df_name)
    save_text(os.path.join(folder_path, GEN_ERROR_FILENAME), error_msg)


def save_fix_error(df_name: str, error_msg: str) -> None:
    folder_path = get_gen_dir(df_name)
    save_text(os.path.join(folder_path, FIX_ERROR_FILENAME), error_msg)
