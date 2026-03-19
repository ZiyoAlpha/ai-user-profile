"""
档案一致性检测模块的数据模型定义

用于判断生成的用户档案 (AllSummaryOutput) 与原始的全量信息点 (list[InfoPoint]) 是否一致
"""

from typing import Annotated, Literal

import operator
from pydantic import BaseModel, Field

from app.schema.infomation_points import InfoPoint
from app.schema.user_insight import AllSummaryOutput


class FactualConflict(BaseModel):
    """事实冲突项"""
    field: str = Field(..., description="冲突的属性/字段")
    info_point_value: str = Field(..., description="信息点中的原文")
    profile_value: str = Field(..., description="档案中的描述")


class Hallucination(BaseModel):
    """AI幻觉/过度推演项"""
    description: str = Field(..., description="具体幻觉内容的描述")
    reason: str = Field(..., description="为什么判定为幻觉")


class Omission(BaseModel):
    """信息遗漏项"""
    missing_info: str = Field(..., description="被遗漏的具体信息")


class ConsistencyDetectionResult(BaseModel):
    """一致性检测结果"""
    conclusion: Literal["完全一致", "基本一致但有瑕疵", "存在严重不一致"] = Field(
        ..., description="总体结论"
    )
    factual_conflicts: list[FactualConflict] = Field(
        default_factory=list, description="事实冲突列表"
    )
    # hallucinations: list[Hallucination] = Field(
    #     default_factory=list, description="过度推演/幻觉列表"
    # )
    # omissions: list[Omission] = Field(
    #     default_factory=list, description="信息遗漏列表"
    # )
    # suggestions: list[str] = Field(
    #     default_factory=list, description="修改建议列表"
    # )


class ConsistencyDetectionOutput(BaseModel):
    """一致性检测的最终输出"""
    user_id: str = Field(..., description="用户ID")
    result: ConsistencyDetectionResult = Field(..., description="一致性检测结果")


class ConsistencyDetectionState(BaseModel):
    """一致性检测的 State 定义

    输入字段：
        - user_id: 用户ID
        - info_points: 该用户的全部信息点列表 (list[InfoPoint])
        - generated_profile: 生成的用户档案 (AllSummaryOutput)

    输出字段：
        - detection_result: 一致性检测结果
        - total_cost: 检测过程的总花费
    """

    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(..., description="用户的全部信息点列表")
    generated_profile: AllSummaryOutput = Field(..., description="生成的用户档案")

    detection_result: ConsistencyDetectionOutput | None = Field(None, description="一致性检测结果")
    total_cost: Annotated[float, operator.add] = Field(0.0, description="检测过程总花费")


class ConsistencyDetectionInput(BaseModel):
    """一致性检测的输入参数"""

    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(..., description="用户的全部信息点列表")
    generated_profile: AllSummaryOutput = Field(..., description="生成的用户档案")
