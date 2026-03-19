"""
档案一致性检测二次验证模块

用于验证detection结果中的冲突是否真实存在，输出验证报告和修正后的检测结果。
"""

from app.agent.detection_verify.schema import (
    ConflictVerificationItem,
    UserVerificationResult,
    VerificationState,
    VerificationInput,
    CorrectedDetectionResult,
)
from app.agent.detection_verify.agent import (
    verification_graph,
    node_verify_conflicts,
)

__all__ = [
    "ConflictVerificationItem",
    "UserVerificationResult",
    "VerificationState",
    "VerificationInput",
    "CorrectedDetectionResult",
    "verification_graph",
    "node_verify_conflicts",
]
