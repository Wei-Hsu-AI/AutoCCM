from dataclasses import dataclass
from typing import Literal, List, Optional

@dataclass
class SimParamConfig:
    data_type: Literal['int', 'float']
    min_value: float
    max_value: float
    distribution: Literal['Gamma', 'Normal', 'Uniform'] = 'Normal'
    mean: float = 0.0
    variance: float = 1.0

@dataclass
class SimulationConfig:
    params: List[SimParamConfig]
    seed: Optional[int] = None
    data_log_path: Optional[str] = None

@dataclass
class CodeDefect:
    defect_type: Literal["syntax_error", "runtime_error", "misleading_behavior"]
    description: str

@dataclass
class GenerationResult:
    """標準化生成結果的回傳結構"""
    raw_output: str
    elapsed_time: float
    input_tokens: int
    output_tokens: int
    func_code: str = ""
    error: Optional[CodeDefect] = None

    @property
    def is_success(self) -> bool:
        return self.error is None and bool(self.func_code)