"""
档案一致性检测模块

用于判断生成的用户档案 (AllSummaryOutput) 与用户全量信息点 (list[InfoPoint]) 是否一致
"""

from app.agent.detection.agent import (
    consistency_detection_graph,
)
from app.agent.detection.schema import (
    ConsistencyDetectionInput,
    ConsistencyDetectionOutput,
    ConsistencyDetectionResult,
    ConsistencyDetectionState,
    FactualConflict,
    Hallucination,
    Omission,
)

__all__ = [
    # Agent
    "consistency_detection_graph",
    # Schema
    "ConsistencyDetectionState",
    "ConsistencyDetectionInput",
    "ConsistencyDetectionOutput",
    "ConsistencyDetectionResult",
    "FactualConflict",
    "Hallucination",
    "Omission",
]
