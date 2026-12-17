from abc import ABC, abstractmethod
import json
import os
from typing import Any

from openai import OpenAI

from config import DEFAULT_OPENAI_MODEL
from models import LLMAction, LLMResponse


class BaseLLMClient(ABC):
    """
    所有 LLM 模型客戶端的抽象基底類別。
    新增其他模型（如 Gemini、Claude、地端模型）時繼承此類別，
    實作 generate 方法並統一回傳 LLMResponse。
    """

    @abstractmethod
    def generate(
        self,
        messages: list[dict],
        spec_file: str | None = None,
        json_schema: dict | None = None,
    ) -> LLMResponse:
        """
        呼叫語言模型並回傳統一的 LLMResponse 物件。
        序列化格式（via .to_dict()）如下：
        {
            "prompt": str,
            "output": str,
            "actions": [
                {
                    "type": str,
                    "queries": list[str]
                }, ...
            ],
            "generation_time_seconds": int | float,
            "usage": dict
        }
        """
        raise NotImplementedError

    @staticmethod
    def _extract_last_user_prompt(messages: list[dict]) -> str:
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user":
                return msg.get("content", "")
        return ""


class OpenAIClient(BaseLLMClient):
    """OpenAI Responses API 的 LLM 客戶端實作。"""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_OPENAI_MODEL,
    ) -> None:
        resolved_key = api_key or os.getenv("OPENAI_API_KEY")
        if not resolved_key:
            raise ValueError("[OpenAI] 找不到 OPENAI_API_KEY 環境變數或未提供 api_key")

        self.model = model
        self._client = OpenAI(api_key=resolved_key)

    @staticmethod
    def _simplify_response(raw_data: Any, prompt_text: str = "") -> LLMResponse:
        """解析並簡化 OpenAI Responses API 的原始回傳資料，轉為統一的 LLMResponse。"""
        if hasattr(raw_data, "model_dump"):
            raw_data = raw_data.model_dump(warnings=False)
        elif hasattr(raw_data, "dict"):
            raw_data = raw_data.dict()
        elif not isinstance(raw_data, dict):
            try:
                raw_data = json.loads(str(raw_data))
            except Exception:
                raw_data = {}

        created_at = raw_data.get("created_at", 0) or 0
        completed_at = raw_data.get("completed_at", 0) or 0
        generation_time_seconds = completed_at - created_at

        actions: list[LLMAction] = []
        output_text = ""

        for item in raw_data.get("output") or []:
            if item.get("type") == "web_search_call":
                action_info = item.get("action") or {}
                actions.append(
                    LLMAction(
                        type=action_info.get("type", "search"),
                        queries=list(action_info.get("queries") or []),
                    )
                )
            elif item.get("type") == "message" and item.get("role") == "assistant":
                for content_block in item.get("content") or []:
                    if content_block.get("type") == "output_text":
                        output_text += content_block.get("text", "")

        return LLMResponse(
            prompt=prompt_text,
            output=output_text,
            actions=actions,
            generation_time_seconds=generation_time_seconds,
            usage=dict(raw_data.get("usage") or {}),
        )

    def generate(
        self,
        messages: list[dict],
        spec_file: str | None = None,
        json_schema: dict | None = None,
    ) -> LLMResponse:
        """
        呼叫 GPT 模型處理對話訊息，支援檔案搜尋 (file_search)、網路搜尋 (web_search) 與結構化輸出。
        提供 spec_file 時使用 file_search；未提供 spec_file 時一律啟用 web_search。
        """
        tools = []
        vector_store_id = None
        file_id = None
        tool_config = None

        try:
            if spec_file:
                with open(spec_file, "rb") as file_stream:
                    uploaded_file = self._client.files.create(
                        file=file_stream,
                        purpose="assistants",
                    )
                file_id = uploaded_file.id

                vector_store = self._client.vector_stores.create(
                    name="IoTtalk Temp Spec Store"
                )
                vector_store_id = vector_store.id

                vs_file = self._client.vector_stores.files.create_and_poll(
                    vector_store_id=vector_store_id,
                    file_id=file_id,
                )

                if vs_file.status != "completed":
                    error_details = getattr(vs_file, "last_error", "無詳細錯誤訊息")
                    raise RuntimeError(
                        f"檔案解析至 Vector Store 失敗。狀態: {vs_file.status}, 錯誤: {error_details}"
                    )

                tools.append({
                    "type": "file_search",
                    "vector_store_ids": [vector_store_id],
                })
                tool_config = {"type": "file_search"}
            else:
                tools.append({"type": "web_search"})
                tool_config = {"type": "web_search"}

            kwargs: dict[str, Any] = {
                "model": self.model,
                "input": messages,
                "tools": tools,
                "tool_choice": tool_config,
            }

            if spec_file:
                kwargs["include"] = ["file_search_call.results"]

            if json_schema:
                kwargs["text"] = {
                    "format": json_schema,
                }

            response = self._client.responses.create(**kwargs)
            prompt_text = self._extract_last_user_prompt(messages)

            return self._simplify_response(response, prompt_text=prompt_text)

        except Exception as e:
            raise RuntimeError(f"[OpenAI] 執行過程中發生錯誤: {e}") from e

        finally:
            # 清理雲端資源，避免殘留暫存檔案與 Vector Store
            if vector_store_id:
                try:
                    self._client.vector_stores.delete(vector_store_id)
                except Exception as e:
                    print(f"[清理警告] Vector Store {vector_store_id} 刪除失敗: {e}")

            if file_id:
                try:
                    self._client.files.delete(file_id)
                except Exception as e:
                    print(f"[清理警告] File {file_id} 刪除失敗: {e}")


def create_llm_client(provider: str = "openai", **kwargs) -> BaseLLMClient:
    """
    工廠函式，供未來 server 初始化時依設定建立對應的 LLM 客戶端。
    未來新增其他 provider 時於此擴充即可。
    """
    normalized = provider.strip().lower()
    if normalized == "openai":
        return OpenAIClient(**kwargs)
    raise ValueError(f"不支援的 LLM provider: {provider}")
