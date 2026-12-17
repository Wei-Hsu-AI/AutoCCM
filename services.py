from typing import Literal

from config import DEFAULT_JF_TEST_TIMEOUT_SEC
from executor import run_jf_test
from llm_client import BaseLLMClient
from models import IDFData, JFData, ODFData
from parsers import (
    find_main_functions,
    parse_generation_output,
    parse_join_function_output,
    parse_url_list,
)
from prompt_builder import (
    build_fix_messages,
    build_parser_fix_messages,
    get_gen_prompt,
    get_jf_prompt,
    get_parser_prompt,
    get_search_prompt,
    build_jf_fix_messages
)
from prompts import CODE_PARSER_SCHEMA
import storage


# 模組層級注入的 LLM 客戶端實例，由外部 server 初始化時注入
_llm_client: BaseLLMClient | None = None


def init_llm_client(client: BaseLLMClient) -> None:
    """在 server 啟動初始化時注入 LLM 客戶端實例。"""
    global _llm_client
    if not isinstance(client, BaseLLMClient):
        raise TypeError("client 必須為 BaseLLMClient 的子類別實例")
    _llm_client = client


def get_llm_client(llm_client: BaseLLMClient | None = None) -> BaseLLMClient:
    """取得目前使用的 LLM 客戶端（支援單次呼叫傳入覆寫）。"""
    client = llm_client or _llm_client
    if client is None:
        raise RuntimeError("尚未注入 LLM Client，請先呼叫 init_llm_client() 完成初始化")
    return client

# =============================================================================
# Join Function
# =============================================================================


def generate_join_function(
    data: JFData,
    target_name: str = "run",
    llm_client: BaseLLMClient | None = None,
) -> dict:
    """
    依 JFData 自動組裝 Prompt 呼叫 LLM 生成 Join Function，
    完成 AST 清理與主函式偵測後，寫入最新檔案並初始化 history.json。
    """
    jf_name = data.jf_name
    gen_response = None

    try:
        client = get_llm_client(llm_client)

        prompt_text = get_jf_prompt(data)
        messages = [{"role": "user", "content": prompt_text}]

        gen_resp = client.generate(messages)
        gen_response = gen_resp.to_dict()

        parsed_data = parse_join_function_output(
            gen_resp.output, target_name=target_name)
        if isinstance(parsed_data, str):
            raise ValueError(parsed_data)

        storage.save_jf_artifacts(
            jf_name=jf_name,
            gen_response=gen_response,
            code=parsed_data["code"],
        )
        storage.append_jf_history(
            jf_name=jf_name,
            record_type="gen",
            gen_response=gen_response,
            code=parsed_data["code"],
        )

        return {
            "success": True,
            "data": parsed_data,
            "error": None,
            "gen_response": gen_response,
            "from_cache": False,
        }

    except Exception as e:
        error_msg = str(e)
        storage.save_jf_gen_error(jf_name, error_msg)

        return {
            "success": False,
            "data": None,
            "error": error_msg,
            "gen_response": gen_response,
            "from_cache": False,
        }


def test_join_function(
    data: JFData,
    code_str: str | None = None,
    timeout_sec: int = DEFAULT_JF_TEST_TIMEOUT_SEC,
    func_name: str | None = "run",
) -> dict:
    """
    依 JFData 中的 input 與 expected_return 自動組裝測試，並在隔離子程序中執行。
    若未傳入 code_str，會自動讀取 jf/<jf_name>/code.py 的最新程式碼。
    """
    jf_name = data.jf_name

    try:
        target_code = code_str if code_str is not None else storage.load_latest_jf_code(
            jf_name)

        resolved_func_name = func_name
        if not resolved_func_name:
            candidates = find_main_functions(target_code)
            if not candidates:
                result = {
                    "success": False,
                    "func_name": None,
                    "error_type": "runtime_error",
                    "error": "[FunctionNotFound] 無法從待測程式碼中偵測主函式名稱",
                }
                storage.save_jf_test_result(jf_name, result)
                return result
            resolved_func_name = candidates[0]

        exec_result = run_jf_test(
            code_str=target_code,
            test_input=data.input,
            expected_return=data.expected_return,
            timeout_sec=timeout_sec,
            func_name=resolved_func_name,
        )

        result = {
            "success": exec_result["success"],
            "func_name": resolved_func_name,
            "error_type": exec_result["error_type"],
            "error": exec_result["error"],
        }
        storage.save_jf_test_result(jf_name, result)
        return result

    except Exception as e:
        result = {
            "success": False,
            "func_name": func_name,
            "error_type": "runtime_error",
            "error": str(e),
        }
        storage.save_jf_test_result(jf_name, result)
        return result


def fix_join_function(
    data: JFData,
    error_msg: str | None = None,
    error_type: Literal["runtime_error", "misleading_behavior"] | None = None,
    target_name: str = "run",
    llm_client: BaseLLMClient | None = None,
) -> dict:
    """
    從 jf/<jf_name>/history.json 讀取完整紀錄並呼叫 LLM 修正 Join Function。
    - runtime_error 使用 P_M_Template
    - misleading_behavior（邏輯／回傳值不符）使用 P_M_Template_misleading_behavior
    若未傳入 error_msg / error_type，會自動讀取最近一次 test_join_function 儲存的測試結果。
    """
    jf_name = data.jf_name
    gen_response = None
    parsed_data = None
    fix_count = None
    messages = None
    resolved_error_type = error_type

    try:
        client = get_llm_client(llm_client)

        history = storage.load_jf_history(jf_name)
        if not history:
            raise FileNotFoundError(f"找不到 {jf_name} 的生成歷史紀錄 (history.json)")

        current_code = storage.load_latest_jf_code(jf_name)

        if error_msg is not None:
            resolved_error = error_msg
            resolved_error_type = error_type or "runtime_error"
        else:
            last_test = storage.load_jf_test_result(jf_name)
            if not last_test or last_test.get("success") or not last_test.get("error"):
                raise ValueError(f"未提供 error_msg，且 {jf_name} 沒有可用的失敗測試紀錄")
            resolved_error = last_test["error"]
            resolved_error_type = error_type or last_test.get(
                "error_type") or "runtime_error"

        fix_count = sum(1 for item in history if item.get("type") == "fix") + 1

        messages = build_jf_fix_messages(
            history=history,
            current_code=current_code,
            error_msg=resolved_error,
            error_type=resolved_error_type,
        )
        gen_resp = client.generate(messages)
        gen_response = gen_resp.to_dict()

        parsed_data = parse_join_function_output(
            gen_resp.output, target_name=target_name)
        if isinstance(parsed_data, str):
            raise ValueError(parsed_data)

        storage.save_jf_artifacts(
            jf_name=jf_name,
            gen_response=gen_response,
            code=parsed_data["code"],
        )
        storage.append_jf_history(
            jf_name=jf_name,
            record_type="fix",
            gen_response=gen_response,
            code=parsed_data["code"],
            error_msg=resolved_error,
            error_type=resolved_error_type,
        )

        return {
            "success": True,
            "data": parsed_data,
            "error": None,
            "error_type": resolved_error_type,
            "gen_response": gen_response,
            "fix_count": fix_count,
            "message": messages,
        }

    except Exception as e:
        err = str(e)
        storage.save_jf_fix_error(jf_name, err)

        return {
            "success": False,
            "data": None,
            "error": err,
            "error_type": resolved_error_type,
            "gen_response": gen_response,
            "fix_count": fix_count,
            "message": messages,
        }

# =============================================================================
# Device Feature (IDF / ODF)
# =============================================================================


def search_device_urls(
    data: IDFData | ODFData,
    use_cache: bool = True,
    llm_client: BaseLLMClient | None = None,
) -> dict:
    """
    執行裝置程式碼或規格的網址搜尋流程（依 df_instance 儲存快取）。
    優先使用 Code Search，若無結果則改用 Spec Search。

    :param data: 裝置資訊物件 (IDFData 或 ODFData)。
    :param use_cache: 是否優先尋找並使用快取；若為 False 則強制重搜並覆蓋快取。
    :param llm_client: (可選) 覆寫全域注入的 LLM 客戶端。
    :return: 包含搜尋結果與狀態的字典。
    """
    df_instance = data.df_instance

    if use_cache:
        try:
            cached = storage.load_search_cache(df_instance)
            if cached is not None:
                spec_resp = cached["spec_search_response"]
                code_resp = cached["code_search_response"]
                active_resp = spec_resp if spec_resp is not None else code_resp

                if "output" not in active_resp:
                    raise KeyError("搜尋快取缺少 'output' 欄位")

                url_list = parse_url_list(active_resp["output"])
                return {
                    "success": bool(url_list),
                    "url_list": url_list,
                    "code_search_response": code_resp,
                    "spec_search_response": spec_resp,
                    "error": None if url_list else "快取紀錄中未包含任何 URL",
                    "from_cache": True,
                }
        except Exception as e:
            error_msg = str(e)
            storage.save_search_error(df_instance, error_msg)
            return {
                "success": False,
                "url_list": [],
                "code_search_response": None,
                "spec_search_response": None,
                "error": error_msg,
                "from_cache": True,
            }

    result = {
        "success": False,
        "url_list": [],
        "code_search_response": None,
        "spec_search_response": None,
        "error": None,
        "from_cache": False,
    }

    try:
        client = get_llm_client(llm_client)
        storage.clear_search_cache(df_instance)

        # 1. 執行 Code Search
        code_search_prompt = get_search_prompt(data, "code")
        code_resp = client.generate(
            [{"role": "user", "content": code_search_prompt}],
        )
        code_search_response = code_resp.to_dict()
        result["code_search_response"] = code_search_response
        storage.save_code_search(df_instance, code_search_response)

        url_list = parse_url_list(code_resp.output)

        # 2. 若 Code Search 找不到，改執行 Spec Search
        if not url_list:
            spec_search_prompt = get_search_prompt(data, "spec")
            spec_resp = client.generate(
                [{"role": "user", "content": spec_search_prompt}],
            )
            spec_search_response = spec_resp.to_dict()
            result["spec_search_response"] = spec_search_response
            storage.save_spec_search(df_instance, spec_search_response)

            url_list = parse_url_list(spec_resp.output)

        result["url_list"] = url_list
        if not url_list:
            result["success"] = False
            result["error"] = "未能找到任何 URL"
        else:
            result["success"] = True

    except Exception as e:
        error_msg = str(e)
        result["error"] = error_msg
        storage.save_search_error(df_instance, error_msg)

    return result


def generate_device_code(
    data: IDFData | ODFData,
    urls: str = "",
    spec_file: str | None = None,
    use_cache: bool = True,
    mode: Literal["idf", "odf"] | None = None,
    llm_client: BaseLLMClient | None = None,
) -> dict:
    """
    呼叫語言模型生成裝置程式碼並解析輸出結果（依 df_name 儲存最新檔案與 history）。

    :param data: 裝置資訊物件 (IDFData 或 ODFData)。
    :param urls: 裝置相關參考網址字串。
    :param spec_file: (可選) 規格檔案路徑。
    :param use_cache: 是否優先尋找並使用快取；若為 False 則重新生成並覆蓋快取與歷史紀錄。
    :param mode: (可選) "idf" 或 "odf"，未傳入時自動依 data 類別決定。
    :param llm_client: (可選) 覆寫全域注入的 LLM 客戶端。
    :return: 包含執行結果的字典。
    """
    df_name = data.df_name
    resolved_mode = mode or data.mode

    if use_cache:
        try:
            cached = storage.load_gen_cache(df_name)
            if cached is not None:
                return {
                    "success": True,
                    "data": cached["parsed_data"],
                    "error": None,
                    "gen_response": cached["gen_response"],
                    "parsed_data": cached["parsed_data"],
                    "from_cache": True,
                }
        except Exception as e:
            error_msg = f"讀取生成快取失敗: {e}"
            storage.save_gen_error(df_name, error_msg)
            return {
                "success": False,
                "data": None,
                "error": error_msg,
                "gen_response": None,
                "parsed_data": None,
                "from_cache": True,
            }

    gen_response = None
    parsed_data = None

    try:
        client = get_llm_client(llm_client)
        storage.clear_gen_cache(df_name)

        prompt_text = get_gen_prompt(data, resolved_mode, urls)
        messages = [{"role": "user", "content": prompt_text}]

        # 1. 生成原始回覆（未提供 spec_file 時會啟用 web_search）
        gen_resp = client.generate(messages, spec_file=spec_file)
        gen_response = gen_resp.to_dict()

        raw_output = gen_resp.output
        if raw_output.strip().startswith("[INVALID_DESCRIPTION]"):
            raise ValueError(raw_output.strip())

        # 2. 進行結構化萃取與 AST 驗證
        parser_prompt = get_parser_prompt(raw_output)
        parser_resp = client.generate(
            [{"role": "user", "content": parser_prompt}],
            json_schema=CODE_PARSER_SCHEMA,
        )

        parsed_data = parse_generation_output(parser_resp.output, df_name)
        if isinstance(parsed_data, str):
            raise ValueError(parsed_data)

        if "code" not in parsed_data:
            raise KeyError("解析後的資料中缺少 'code' 欄位")

        # 3. 寫入最新檔案並初始化 history.json
        storage.save_gen_artifacts(
            df_name=df_name,
            gen_response=gen_response,
            parsed_data=parsed_data,
            code=parsed_data["code"],
        )
        storage.append_history(
            df_name=df_name,
            record_type="gen",
            gen_response=gen_response,
            parsed_data=parsed_data,
            code=parsed_data["code"],
        )

        return {
            "success": True,
            "data": parsed_data,
            "error": None,
            "gen_response": gen_response,
            "parsed_data": parsed_data,
            "from_cache": False,
        }

    except Exception as e:
        error_msg = str(e)
        storage.save_gen_error(df_name, error_msg)

        return {
            "success": False,
            "data": None,
            "error": error_msg,
            "gen_response": gen_response,
            "parsed_data": parsed_data,
            "from_cache": False,
        }


def fix_device_code(
    data: IDFData | ODFData,
    error_msg: str,
    spec_file: str | None = None,
    llm_client: BaseLLMClient | None = None,
) -> dict:
    """
    從 history.json 讀取完整生成與修正紀錄，組裝對話並呼叫 LLM 修正程式碼。
    修正成功後會直接覆蓋最新的 code.py、gen.json、parser.json，並將本次紀錄附加至 history.json。

    :param data: 裝置資訊物件 (IDFData 或 ODFData)。
    :param error_msg: 執行程式碼時發生的錯誤訊息；若未傳入則回退讀取 output.txt。
    :param spec_file: (可選) 規格檔案路徑。
    :param llm_client: (可選) 覆寫全域注入的 LLM 客戶端。
    :return: 包含執行結果的字典。
    """
    df_name = data.df_name
    gen_response = None
    parsed_data = None
    fix_count = None
    messages = None

    try:
        client = get_llm_client(llm_client)

        history = storage.load_history(df_name)
        if not history:
            raise FileNotFoundError(f"找不到 {df_name} 的生成歷史紀錄 (history.json)")

        current_code = storage.load_latest_code(df_name)
        fix_count = sum(1 for item in history if item.get("type") == "fix") + 1

        # 1. 組裝歷史對話並生成修正後的原始回覆
        messages = build_fix_messages(history, current_code, error_msg)
        gen_resp = client.generate(messages, spec_file=spec_file)
        gen_response = gen_resp.to_dict()

        raw_output = gen_resp.output

        # 2. 進行結構化萃取與 AST 驗證
        parser_messages = build_parser_fix_messages(history, raw_output)
        parser_resp = client.generate(
            parser_messages,
            json_schema=CODE_PARSER_SCHEMA,
        )

        parsed_data = parse_generation_output(parser_resp.output, df_name)
        if isinstance(parsed_data, str):
            raise ValueError(parsed_data)

        if "code" not in parsed_data:
            raise KeyError("解析後的資料中缺少 'code' 欄位")

        # 3. 解析通過後才覆蓋最新檔案並附加至 history.json
        storage.save_gen_artifacts(
            df_name=df_name,
            gen_response=gen_response,
            parsed_data=parsed_data,
            code=parsed_data["code"],
        )
        storage.append_history(
            df_name=df_name,
            record_type="fix",
            gen_response=gen_response,
            parsed_data=parsed_data,
            code=parsed_data["code"],
            error_msg=error_msg,
        )

        return {
            "success": True,
            "data": parsed_data,
            "error": None,
            "gen_response": gen_response,
            "parsed_data": parsed_data,
            "fix_count": fix_count,
            "message": messages,
        }

    except Exception as e:
        err = str(e)
        storage.save_fix_error(df_name, err)

        return {
            "success": False,
            "data": None,
            "error": err,
            "gen_response": gen_response,
            "parsed_data": parsed_data,
            "fix_count": fix_count,
            "message": messages,
        }
