from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Recommend(BaseModel):
    model_config = ConfigDict(extra="forbid")
    piece: Code
    # 可选：只重算某条旧建议对应的候选；为空则推荐全部疑似同件。
    other_piece: Code | None = None


class MergeGroups(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    left_piece: Code
    right_piece: Code
    # 建议生成时的全局结构代次，落账前按新状态复核。
    expected_epoch: int
    suggestion: Code | None = None


class MarkDifferent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    left_piece: Code
    right_piece: Code
    expected_epoch: int
    suggestion: Code | None = None


class SaveSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    piece: Code
    other_piece: Code
