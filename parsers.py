import ast
import json
import re
import textwrap


# =============================================================================
# 共用底層解析與 AST 工具
# =============================================================================

def parse_url_list(raw_output: str | list) -> list:
    """將搜尋模型回傳的 URL 列表字串安全轉為 Python list。"""
    if isinstance(raw_output, list):
        return raw_output
    if not raw_output:
        return []

    cleaned = raw_output.strip()
    match = re.search(
        r"```(?:python|json)?\s*(.*?)\s*```",
        cleaned,
        flags=re.S | re.IGNORECASE,
    )
    if match:
        cleaned = match.group(1).strip()

    if not cleaned or cleaned == "[]":
        return []

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        parsed = ast.literal_eval(cleaned)

    return parsed if isinstance(parsed, list) else []


def _clean_nbsp(content: str) -> str:
    """
    替換字串中的不換行空格 (NBSP, \xa0) 為一般空格。
    防止 Python AST 解析器遇到 NBSP 時拋出 SyntaxError。
    """
    return content.replace("\xa0", " ")


def _extract_code_blocks(
    content: str,
    fallback_generic_fence: bool = False,
) -> list[str]:
    """
    從 Markdown 文字中逐行擷取 Python 程式碼區塊，並自動相容未閉合的尾端區塊。
    若 fallback_generic_fence 為 True，在找不到 ```python 區塊時會退回尋找無語言標籤的 ``` 區塊。
    """
    lines = content.splitlines()

    def _scan(open_pattern: str) -> list[str]:
        blocks: list[str] = []
        current: list[str] = []
        inside = False

        for line in lines:
            stripped = line.strip()
            if not inside and re.match(open_pattern, stripped, re.IGNORECASE):
                inside = True
                current = []
            elif inside and stripped == "```":
                blocks.append(textwrap.dedent("\n".join(current)))
                inside = False
            elif inside:
                current.append(line)

        if inside and current:
            blocks.append(textwrap.dedent("\n".join(current)))

        return blocks

    blocks = _scan(r"^```(?:python|py)$")
    if not blocks and fallback_generic_fence:
        blocks = _scan(r"^```$")

    return blocks


def _is_main_guard(node: ast.AST) -> bool:
    """判斷 AST 節點是否為 if __name__ == '__main__': 區塊。"""
    if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
        left = node.test.left
        if isinstance(left, ast.Name) and left.id == "__name__":
            return True
    return False


def _extract_node_snippet(node: ast.AST, source_lines: list[str]) -> str:
    """依據 AST 節點行號（含 decorator）還原乾淨的原始碼片段。"""
    start_line = node.lineno
    decorators = getattr(node, "decorator_list", None)
    if decorators:
        start_line = min(start_line, decorators[0].lineno)

    start = start_line - 1
    end = getattr(node, "end_lineno", None) or node.lineno
    return textwrap.dedent("\n".join(source_lines[start:end]))


def _extract_json_dict(content: str) -> dict:
    """
    從字串中尋找並解析 JSON 區塊。
    支援帶有 Markdown 標籤 (```json ... ```) 的格式或純 JSON 字串。
    """
    match = re.search(
        r"```(?:json)?\s*(.*?)\s*```",
        content,
        flags=re.S | re.IGNORECASE,
    )
    json_str = match.group(1).strip() if match else content.strip()

    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"[JSONParseError] 無法解析 JSON: {e}") from e


# =============================================================================
# Join Function 程式碼解析
# =============================================================================

def _clean_jf_ast_code(tree: ast.AST, source_lines: list[str]) -> list[str]:
    """
    Join Function 專用（白名單策略）：
    保留函式/類別定義、import、賦值、try、非 main guard 的 if 以及物件方法呼叫，
    自動過濾最外層純函式呼叫（例如模型附帶的測試範例呼叫）。
    """
    snippets = []

    for node in tree.body:
        keep_node = False

        if isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
                ast.Import,
                ast.ImportFrom,
                ast.Assign,
                ast.AnnAssign,
                ast.Try,
            ),
        ):
            keep_node = True
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            # 物件方法呼叫 (如 logging.basicConfig(...)) 保留；純函式呼叫捨棄
            if isinstance(node.value.func, ast.Attribute):
                keep_node = True
        elif isinstance(node, ast.If) and not _is_main_guard(node):
            keep_node = True

        if keep_node:
            snippets.append(_extract_node_snippet(node, source_lines))

    return snippets


def find_main_functions(source_code: str, target_name: str = "run") -> list[str]:
    """
    從 Python 原始碼中找出主函式名稱。
    優先檢查是否包含 target_name；若無則透過 AST 找出未被其他函式內部呼叫的頂層函式。
    """
    class _MainFunctionFinder(ast.NodeVisitor):
        def __init__(self) -> None:
            self.defined_funcs: set[str] = set()
            self.called_funcs: set[str] = set()
            self.in_function_depth = 0

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.defined_funcs.add(node.name)
            self.in_function_depth += 1
            self.generic_visit(node)
            self.in_function_depth -= 1

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self.defined_funcs.add(node.name)
            self.in_function_depth += 1
            self.generic_visit(node)
            self.in_function_depth -= 1

        def visit_Call(self, node: ast.Call) -> None:
            if self.in_function_depth > 0 and isinstance(node.func, ast.Name):
                self.called_funcs.add(node.func.id)
            self.generic_visit(node)

    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return []

    finder = _MainFunctionFinder()
    finder.visit(tree)

    if target_name in finder.defined_funcs:
        return [target_name]

    main_funcs = finder.defined_funcs - finder.called_funcs
    return sorted(main_funcs)


def parse_join_function_output(content: str, target_name: str = "run") -> dict | str:
    """
    從 LLM 原始回應中逐區塊抽取、清理並驗證 Join Function 程式碼，同時辨識主函式名稱。
    成功回傳 {"code": str, "func_name": str, "main_functions": list[str]}；
    失敗直接回傳錯誤訊息字串。
    """
    cleaned_content = _clean_nbsp(content)
    code_blocks = _extract_code_blocks(
        cleaned_content, fallback_generic_fence=True)
    candidates = code_blocks if code_blocks else [
        textwrap.dedent(cleaned_content)]

    func_snippets: list[str] = []
    syntax_errors: list[str] = []

    for idx, source in enumerate(candidates, start=1):
        source = source.strip()
        if not source:
            continue

        try:
            tree = ast.parse(source)
        except SyntaxError as e:
            syntax_errors.append(
                f"Block {idx}: {e}" if code_blocks else str(e))
            continue

        # 略過沒有任何函式、類別或變數定義的零碎片段
        has_structure = any(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                       ast.ClassDef, ast.Assign))
            for n in tree.body
        )
        if not has_structure:
            continue

        source_lines = source.splitlines()
        func_snippets.extend(_clean_jf_ast_code(tree, source_lines))

    clean_code = "\n\n".join(func_snippets).strip()

    if not clean_code:
        if syntax_errors:
            err_msg = "; ".join(
                syntax_errors[:5]) if code_blocks else syntax_errors[0]
            return f"[SyntaxError] 無法解析 Join Function 程式碼: {err_msg}"
        return "[FunctionNotFound] 回應中未包含有效的 Python 函式定義"

    main_functions = find_main_functions(clean_code, target_name=target_name)
    if not main_functions:
        return f"[FunctionNotFound] 找不到可用的主函式（預期 '{target_name}'）"

    return {
        "code": clean_code,
        "func_name": main_functions[0],
        "main_functions": main_functions,
    }

# =============================================================================
# Device Feature (IDF / ODF) 程式碼解析
# =============================================================================


def _clean_ast_code(
    tree: ast.AST,
    source_lines: list[str],
    function_name: str | None = None,
) -> str:
    """
    Device Code 專用（黑名單策略）：
    預設保留所有全域節點，僅剔除 main guard 以及最外層直接執行目標函式或 print/assert 的測試代碼。
    """
    func_snippets = []

    for node in tree.body:
        drop_node = False

        if _is_main_guard(node):
            drop_node = True
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Name):
                if function_name and func.id == function_name:
                    drop_node = True
                elif func.id in ("print", "assert"):
                    drop_node = True
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Name) and function_name and func.id == function_name:
                drop_node = True

        if not drop_node:
            func_snippets.append(_extract_node_snippet(node, source_lines))

    return "\n\n".join(func_snippets) if func_snippets else ""


def _validate_and_clean_target_code(raw_code: str, function_name: str) -> dict:
    """
    驗證程式碼字串是否符合 Python 語法，並確認是否包含指定的目標函式。
    若內容包含 Markdown 標籤，會自動提取其中的 Python 程式碼區塊進行驗證。
    """
    content = _clean_nbsp(raw_code)
    code_blocks = _extract_code_blocks(content, fallback_generic_fence=False)
    candidates = code_blocks if code_blocks else [content]

    syntax_errors = []
    valid_ast_count = 0

    for idx, candidate in enumerate(candidates, start=1):
        candidate = candidate.strip()
        if not candidate:
            continue

        try:
            tree = ast.parse(candidate)
            valid_ast_count += 1

            target_func = next(
                (
                    n
                    for n in tree.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name == function_name
                ),
                None,
            )

            if target_func:
                source_lines = candidate.splitlines()
                final_code = _clean_ast_code(
                    tree, source_lines, function_name) or candidate
                return {"code": final_code, "tree": tree, "lines": source_lines}

        except SyntaxError as e:
            syntax_errors.append(
                f"Block {idx}: {e}" if code_blocks else str(e))

    if valid_ast_count > 0:
        return {"error": f"[FunctionNotFound] 找不到指定的目標函式 '{function_name}'"}

    if syntax_errors:
        err_msg = "; ".join(
            syntax_errors[:5]) if code_blocks else syntax_errors[0]
        prefix = (
            "[SyntaxError] 所有 Python code block 皆無法通過 AST 解析："
            if code_blocks
            else "[SyntaxError] "
        )
        return {"error": f"{prefix}{err_msg}"}

    return {"error": f"[FunctionNotFound] 找不到指定的目標函式 '{function_name}'"}


def _format_missing_info(raw_missing_info: list) -> list[dict]:
    """格式化缺漏連線資訊，確保每個物件都具備 name 與 hint 鍵值。"""
    formatted = []
    if not isinstance(raw_missing_info, list):
        return formatted

    for item in raw_missing_info:
        if isinstance(item, dict) and "name" in item:
            formatted.append({
                "name": item["name"],
                "hint": item.get("hint", "Format parsing failed"),
            })

    return formatted


def parse_generation_output(content: str, function_name: str) -> dict | str:
    """
    解析 Device Code 的結構化 JSON 輸出，並透過 AST 驗證與清理目標函式程式碼。
    成功時回傳字典；失敗時回傳錯誤訊息字串。
    """
    if content.strip().startswith("[INVALID_DESCRIPTION]"):
        return content.strip()

    try:
        data = _extract_json_dict(content)
    except ValueError as e:
        return str(e)

    try:
        raw_code = data["code"]
        pkg_list = data["python_packages"]
        missing_info = data["missing_connection_info"]
    except KeyError as e:
        return f"[KeyError] 缺少必要欄位: {e}"

    ast_result = _validate_and_clean_target_code(raw_code, function_name)
    if "error" in ast_result:
        return ast_result["error"]

    return {
        "summary": data.get("summary", ""),
        "python_packages": pkg_list,
        "code": ast_result["code"],
        "missing_connection_info": _format_missing_info(missing_info),
    }


# =============================================================================
# 以下為已停用的舊策略解析函式 (json_schema / regex_extract)，保留註解備查
# =============================================================================

# def parse_generation_output_json_format(content: str, function_name: str) -> dict | str:
#     if content.strip().startswith("[INVALID_DESCRIPTION]"):
#         return content.strip()
#
#     try:
#         data = _extract_json_dict(content)
#     except ValueError as e:
#         return str(e)
#
#     invalid_desc = data.get("invalid_description", "")
#     if invalid_desc and str(invalid_desc).strip():
#         return f"[INVALID_DESCRIPTION] {str(invalid_desc).strip()}"
#
#     try:
#         raw_code = data["code"]
#         pkg_list = data["python_packages"]
#         missing_info = data["missing_connection_info"]
#     except KeyError as e:
#         return f"[KeyError] 缺少必要欄位: {e}"
#
#     ast_result = _validate_and_clean_target_code(raw_code, function_name)
#     if "error" in ast_result:
#         return ast_result["error"]
#
#     return {
#         "summary": data.get("summary", ""),
#         "python_packages": pkg_list,
#         "code": ast_result["code"],
#         "missing_connection_info": _format_missing_info(missing_info),
#     }


# def _extract_missing_info_from_regex(lines: list[str]) -> list[dict]:
#     missing_info = []
#     seen_missing_names = set()
#
#     for i, line in enumerate(lines):
#         missing_match = re.search(r"#\s*@MISSING:\s*(\{.*?\})", line)
#         if not missing_match:
#             continue
#
#         json_str = missing_match.group(1).strip()
#         var_name = None
#         hint = "Format parsing failed"
#
#         try:
#             parsed_json = json.loads(json_str)
#             var_name = parsed_json.get("name")
#             hint = parsed_json.get("hint", hint)
#         except json.JSONDecodeError:
#             pass
#
#         if not var_name:
#             inline_match = re.match(r"^\s*([A-Z0-9_]+)\s*=[^#]*#", line)
#             if inline_match:
#                 var_name = inline_match.group(1).strip()
#             else:
#                 for j in range(i + 1, len(lines)):
#                     next_line = lines[j].strip()
#                     if not next_line or next_line.startswith("#"):
#                         continue
#
#                     above_match = re.match(r"^([A-Z0-9_]+)\s*=", next_line)
#                     if above_match:
#                         var_name = above_match.group(1).strip()
#                     break
#
#         if var_name and var_name not in seen_missing_names:
#             missing_info.append({
#                 "name": var_name,
#                 "hint": hint,
#             })
#             seen_missing_names.add(var_name)
#
#     return missing_info


# def parse_generation_output_regex_extract(content: str, function_name: str) -> dict | str:
#     ast_result = _validate_and_clean_target_code(content, function_name)
#     if "error" in ast_result:
#         return ast_result["error"]
#
#     lines = ast_result["lines"]
#     clean_code = ast_result["code"]
#
#     raw_source_code = "\n".join(lines)
#     pkg_list = []
#
#     pkg_pattern = r"#\s*@PKG:[ \t]*(.+)"
#     pkg_match = re.search(pkg_pattern, raw_source_code)
#     if pkg_match:
#         raw_pkgs = pkg_match.group(1).split(",")
#         pkg_list = [pkg.strip() for pkg in raw_pkgs if pkg.strip()]
#
#     missing_info = _extract_missing_info_from_regex(lines)
#
#     return {
#         "python_packages": pkg_list,
#         "code": clean_code,
#         "missing_connection_info": missing_info,
#     }
