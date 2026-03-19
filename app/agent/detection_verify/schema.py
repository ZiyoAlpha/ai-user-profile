"""
档案一致性检测二次验证模块的数据模型定义

用于对detection结果中的冲突进行二次验证，判断冲突是否真实存在
"""

from typing import Annotated, Literal

import operator
from pydantic import BaseModel, Field

from app.schema.infomation_points import InfoPoint


class ConflictVerificationItem(BaseModel):
    """单个冲突验证项"""
    original_field: str = Field(..., description="原始冲突字段")
    original_info_point_value: str = Field(..., description="原始信息点中的描述")
    original_profile_value: str = Field(..., description="原始档案中的描述")
    is_real_conflict: bool = Field(..., description="是否为真实冲突")
    reason: str = Field(..., description="判断理由")
    found_in_info_points: bool = Field(..., description="是否在信息点中找到了相关内容")
    found_content: str | None = Field(None, description="在信息点中找到的相关内容")


class UserVerificationResult(BaseModel):
    """单用户验证结果"""
    user_id: str = Field(..., description="用户ID")
    original_conclusion: str = Field(..., description="原始结论")
    verified_conflicts: list[ConflictVerificationItem] = Field(
        default_factory=list, description="验证后的冲突列表"
    )
    corrected_conclusion: str | None = Field(None, description="修正后的结论（如果需要修正）")
    conclusion_change_reason: str | None = Field(None, description="结论变更理由")


class VerificationState(BaseModel):
    """验证流程的 State 定义

    输入字段：
        - user_id: 用户ID
        - info_points: 该用户的全部信息点列表
        - original_conclusion: 原始检测结论
        - original_conflicts: 原始冲突列表

    输出字段：
        - verification_result: 验证结果
        - total_cost: 验证过程的总花费
    """

    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(..., description="用户的全部信息点列表")
    original_conclusion: str = Field(..., description="原始检测结论")
    original_conflicts: list[dict] = Field(..., description="原始冲突列表")

    verification_result: UserVerificationResult | None = Field(None, description="验证结果")
    total_cost: Annotated[float, operator.add] = Field(0.0, description="验证过程总花费")


class VerificationInput(BaseModel):
    """验证流程的输入参数"""

    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(..., description="用户的全部信息点列表")
    original_conclusion: str = Field(..., description="原始检测结论")
    original_conflicts: list[dict] = Field(..., description="原始冲突列表")


class CorrectedDetectionResult(BaseModel):
    """修正后的检测结果"""
    user_id: str = Field(..., description="用户ID")
    original_result: dict = Field(..., description="原始检测结果")
    verification_result: UserVerificationResult = Field(..., description="验证结果")
    corrected_result: dict = Field(..., description="修正后的检测结果")
    total_cost: float = Field(0.0, description="总花费")
