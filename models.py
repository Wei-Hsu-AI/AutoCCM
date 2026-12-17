from dataclasses import asdict, dataclass, field
from typing import Any, Literal


@dataclass
class LLMAction:
    type: str
    queries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LLMAction":
        return cls(
            type=data.get("type", ""),
            queries=list(data.get("queries") or []),
        )


@dataclass
class LLMResponse:
    prompt: str
    output: str
    actions: list[LLMAction] = field(default_factory=list)
    generation_time_seconds: int | float = 0
    usage: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LLMResponse":
        raw_actions = data.get("actions") or []
        parsed_actions = [
            a if isinstance(a, LLMAction) else LLMAction.from_dict(a)
            for a in raw_actions
        ]
        return cls(
            prompt=data.get("prompt", ""),
            output=data.get("output", ""),
            actions=parsed_actions,
            generation_time_seconds=data.get(
                "generation_time_seconds", 0) or 0,
            usage=dict(data.get("usage") or {}),
        )


@dataclass
class JFData:
    jf_name: str
    parameter_description: str
    behavior_description: str
    input: Any
    expected_return: Any

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "JFData":
        return cls(
            jf_name=data.get("jf_name", ""),
            parameter_description=data.get("parameter_description", ""),
            behavior_description=data.get("behavior_description", ""),
            input=data.get("input"),
            expected_return=data.get("expected_return"),
        )


@dataclass
class Param:
    data_type: str
    range: str
    unit: str


@dataclass
class BaseDeviceFeature:
    df_instance: str
    df_name: str
    env: str
    params: list[Param]

    @property
    def mode(self) -> Literal["idf", "odf"]:
        raise NotImplementedError

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class IDFData(BaseDeviceFeature):
    @property
    def mode(self) -> Literal["idf", "odf"]:
        return "idf"

    @classmethod
    def from_dict(cls, data: dict) -> "IDFData":
        parsed_params = [Param(**p) for p in data.get("params", [])]
        return cls(
            df_instance=data.get("df_instance", ""),
            df_name=data.get("df_name", ""),
            env=data.get("env", ""),
            params=parsed_params,
        )


@dataclass
class ODFData(BaseDeviceFeature):
    description: str

    @property
    def mode(self) -> Literal["idf", "odf"]:
        return "odf"

    @classmethod
    def from_dict(cls, data: dict) -> "ODFData":
        if "description" not in data or not data["description"]:
            raise ValueError("ODF data 必須包含 description 欄位")

        parsed_params = [Param(**p) for p in data.get("params", [])]
        return cls(
            df_instance=data.get("df_instance", ""),
            df_name=data.get("df_name", ""),
            env=data.get("env", ""),
            params=parsed_params,
            description=data["description"],
        )
