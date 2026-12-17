import json
import re
from typing import Literal

from models import IDFData, JFData, ODFData


def get_jf_prompt(data: JFData) -> str:
    """建立 Join Function 生成用的 Prompt 提示詞。"""
    from prompts import P_JF_Template

    return P_JF_Template.format(**data.to_dict())


def get_jf_fix_prompt(
    function_code: str,
    error_msg: str,
    error_type: Literal["runtime_error",
                        "misleading_behavior"] = "runtime_error",
) -> str:
    """
    建立 Join Function 修正用的 Prompt 提示詞。
    - runtime_error -> P_M_Template
    - misleading_behavior -> P_M_Template_misleading_behavior
    """
    from prompts import P_M_Template, P_M_Template_misleading_behavior

    if error_type == "misleading_behavior":
        template = P_M_Template_misleading_behavior
    elif error_type == "runtime_error":
        template = P_M_Template
    else:
        raise ValueError(f"未知的 error_type: {error_type}")

    return template.format(
        function_code=function_code,
        error_msg=error_msg,
    )


def build_jf_fix_messages(
    history: list[dict],
    current_code: str,
    error_msg: str,
    error_type: Literal["runtime_error",
                        "misleading_behavior"] = "runtime_error",
) -> list[dict]:
    """
    依據 Join Function 的歷史紀錄，組裝修正階段的多輪對話訊息。
    """
    messages = []

    for record in history:
        gen_resp = record.get("gen_response") or {}
        prompt = record.get("prompt") or gen_resp.get("prompt", "")
        output = gen_resp.get("output", "")

        messages.append({"role": "user", "content": prompt})
        messages.append({"role": "assistant", "content": output})

    curr_prompt = get_jf_fix_prompt(
        current_code, error_msg, error_type=error_type)
    messages.append({"role": "user", "content": curr_prompt})

    return messages


def get_search_prompt(
    data: IDFData | ODFData,
    search_type: Literal["code", "spec"],
) -> str:
    """根據指定的搜尋類型，建立對應的 Prompt 提示詞。"""
    from prompts import P_CodeSearch_Template, P_SpecificationSearch_Template

    data_dict = data.to_dict()

    if search_type == "code":
        return P_CodeSearch_Template.format(**data_dict)
    if search_type == "spec":
        return P_SpecificationSearch_Template.format(**data_dict)
    raise ValueError(f"未知的 search_type: {search_type}")


def _construct_gen_prompt(
    data: IDFData | ODFData,
    idf_template: str | None = None,
    odf_template: str | None = None,
    urls: str = "",
) -> str:
    """
    建構裝置生成用的 Prompt 提示詞。
    若提供 urls，會在樣板最前方加入讀取 URL 的指示。
    """
    data_dict = data.to_dict()
    params = data.params
    url_prefix = "Before coding, read the URLs: {urls}\n"

    if idf_template is not None:
        active_idf_template = url_prefix + idf_template if urls else idf_template

        units = []
        ranges = []
        data_types = []

        data_range_text = (
            "Convert raw sensor output to physical units ({units}), then linearly map "
            "the value from the device's measurement range to the target range {ranges} and clamp."
        )

        for p in params:
            if p.data_type:
                data_types.append(p.data_type)

            rng = p.range
            if rng and str(rng) != "[]":
                units.append(str(p.unit).strip())
                ranges.append(str(rng))

        data_type_str = ", ".join(data_types)

        range_text = ""
        if units and ranges:
            units_str = ", ".join(filter(None, units))
            ranges_str = ", ".join(ranges)
            range_text = data_range_text.format(
                units=units_str, ranges=ranges_str)

        format_kwargs = {
            "data_range_text": range_text,
            "data_type": data_type_str,
            "urls": urls,
            **data_dict,
        }
        return active_idf_template.format(**format_kwargs)

    if odf_template is not None:
        active_odf_template = url_prefix + odf_template if urls else odf_template

        formatted_parts = []
        for p in params:
            dtype = p.data_type
            rng = str(p.range)

            match = re.search(r"\[(.*?)\]", rng)
            if match and match.group(1):
                clean_range = match.group(1).replace(
                    ", ", "~").replace(",", "~")
                formatted_parts.append(f"{dtype} ({clean_range})")
            else:
                formatted_parts.append(dtype)

        data_schema = f"[{', '.join(formatted_parts)}]"

        format_kwargs = {
            "data_schema": data_schema,
            "urls": urls,
            **data_dict,
        }
        return active_odf_template.format(**format_kwargs)

    return ""


def get_gen_prompt(
    data: IDFData | ODFData,
    mode: Literal["idf", "odf"],
    urls: str = "",
) -> str:
    """根據裝置模式取得對應的程式碼生成 Prompt。"""
    from prompts import P_IDF_Template, P_ODF_Template

    if mode == "idf":
        template = P_IDF_Template
        return _construct_gen_prompt(data, idf_template=template, urls=urls)

    if mode == "odf":
        template = P_ODF_Template
        return _construct_gen_prompt(data, odf_template=template, urls=urls)

    raise ValueError(f"未知 mode: {mode}")


def get_fix_prompt(function_code: str, error_msg: str) -> str:
    """建立用於修復程式碼錯誤的 Prompt 提示詞。"""
    from prompts import P_M_Template
    template = P_M_Template

    return template.format(
        function_code=function_code,
        error_msg=error_msg,
    )


def get_parser_prompt(model_output: str) -> str:
    """建立用於結構化萃取模型輸出的 Prompt 提示詞。"""
    from prompts import P_Parser_Template

    return P_Parser_Template.format(model_output=model_output)


def build_fix_messages(
    history: list[dict],
    current_code: str,
    error_msg: str,
) -> list[dict]:
    """
    依據完整生成／修正歷史紀錄，組裝程式碼修正階段的多輪對話訊息。
    純函式，不依賴檔案系統。
    """
    messages = []

    for record in history:
        gen_resp = record.get("gen_response") or {}
        prompt = record.get("prompt") or gen_resp.get("prompt", "")
        output = gen_resp.get("output", "")

        messages.append({"role": "user", "content": prompt})
        messages.append({"role": "assistant", "content": output})

    curr_prompt = get_fix_prompt(current_code, error_msg)
    messages.append({"role": "user", "content": curr_prompt})

    return messages


def build_parser_fix_messages(
    history: list[dict],
    raw_output: str,
) -> list[dict]:
    """
    依據完整生成／修正歷史紀錄，組裝結構化萃取階段的多輪對話訊息。
    純函式，不依賴檔案系統。
    """
    messages = []

    for record in history:
        gen_resp = record.get("gen_response") or {}
        prompt = record.get("prompt") or gen_resp.get("prompt", "")
        parsed_data = record.get("parsed_data", {})
        parsed_text = json.dumps(parsed_data, indent=4, ensure_ascii=False)

        messages.append({"role": "user", "content": prompt})
        messages.append({"role": "assistant", "content": parsed_text})

    parser_prompt = get_parser_prompt(raw_output)
    messages.append({"role": "user", "content": parser_prompt})

    return messages
