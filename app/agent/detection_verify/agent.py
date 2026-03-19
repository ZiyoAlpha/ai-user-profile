"""
档案一致性检测二次验证 Agent

用于验证detection结果中的冲突是否真实存在
"""

import asyncio
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from loguru import logger
from pydantic import BaseModel

from app.agent.detection_verify.prompt import get_verification_prompt
from app.agent.detection_verify.schema import (
    ConflictVerificationItem,
    UserVerificationResult,
    VerificationState,
)
from app.agent.info_points.util import async_timer
from app.llm.llm_client import doubao_llm_client as llm_client

model_name = "doubao-seed-2-0-pro-260215"


class VerificationOutput(BaseModel):
    """LLM输出的验证结果结构"""
    verified_conflicts: list[ConflictVerificationItem]
    corrected_conclusion: str | None = None
    conclusion_change_reason: str | None = None


@async_timer("档案一致性二次验证")
async def node_verify_conflicts(state: VerificationState) -> dict[str, Any]:
    """验证档案一致性检测的结果"""

    info_points = state.info_points
    original_conclusion = state.original_conclusion
    original_conflicts = state.original_conflicts

    logger.info(
        "开始二次验证，用户ID: {}，原始结论: {}，冲突数量: {}",
        state.user_id,
        original_conclusion,
        len(original_conflicts),
    )

    # 如果没有冲突，直接返回
    if not original_conflicts:
        verification_result = UserVerificationResult(
            user_id=state.user_id,
            original_conclusion=original_conclusion,
            verified_conflicts=[],
            corrected_conclusion=None,
            conclusion_change_reason=None,
        )
        return {
            "verification_result": verification_result,
            "total_cost": 0.0,
        }

    try:
        # 将信息点列表转换为精简的 JSON 字符串
        info_points_simplified = [
            {
                "title": ip.title,
                "information_point": ip.information_point,
                "fact": ip.fact[:150] if ip.fact and len(ip.fact) > 150 else ip.fact,
                "scene_category": ip.scene_category,
                "source": ip.source if ip.source != '行为数据' else '',
            }
            for ip in info_points
        ]
        info_points_str = json.dumps(info_points_simplified, ensure_ascii=False)
        original_conflicts_str = json.dumps(original_conflicts, ensure_ascii=False)

        prompt = get_verification_prompt(
            info_points=info_points_str,
            original_conflicts=original_conflicts_str,
            original_conclusion=original_conclusion,
        )
        logger.debug("提示词长度: {}", len(prompt))

        response, cost = await llm_client.call_structured(
            prompt,
            "",
            VerificationOutput,
            model_name=model_name,
            temperature=0.2,
            max_tokens=8192,
        )

        # 强制约束：只保留原始冲突字段的验证结果
        original_fields = {c["field"] for c in original_conflicts}
        filtered_conflicts = [
            vc for vc in response.verified_conflicts
            if vc.original_field in original_fields
        ]

        # 检查是否有缺失字段，补充默认值（保守处理：缺失的默认为真实冲突）
        output_fields = {vc.original_field for vc in filtered_conflicts}
        missing_fields = original_fields - output_fields
        if missing_fields:
            logger.warning(
                "用户 {} 验证缺失字段: {}，将补充为真实冲突",
                state.user_id,
                missing_fields,
            )
            for conflict in original_conflicts:
                if conflict["field"] in missing_fields:
                    filtered_conflicts.append(
                        ConflictVerificationItem(
                            original_field=conflict["field"],
                            original_info_point_value=conflict["info_point_value"],
                            original_profile_value=conflict["profile_value"],
                            is_real_conflict=True,
                            reason="LLM未输出该字段的验证结果，默认标记为真实冲突",
                            found_in_info_points=False,
                            found_content=None,
                        )
                    )

        # 如果数量不一致，记录警告
        if len(filtered_conflicts) != len(original_conflicts):
            logger.warning(
                "用户 {} 验证输出数量不一致，原始 {} 个，输出 {} 个，已修正为 {} 个",
                state.user_id,
                len(original_conflicts),
                len(response.verified_conflicts),
                len(filtered_conflicts),
            )

        logger.info(
            "二次验证完成，用户ID: {}，修正结论: {}，花费: {}元",
            state.user_id,
            response.corrected_conclusion or "无需修正",
            cost,
        )

        # 构建验证结果
        verification_result = UserVerificationResult(
            user_id=state.user_id,
            original_conclusion=original_conclusion,
            verified_conflicts=filtered_conflicts,
            corrected_conclusion=response.corrected_conclusion,
            conclusion_change_reason=response.conclusion_change_reason,
        )

        return {
            "verification_result": verification_result,
            "total_cost": cost,
        }
    except Exception as e:
        logger.exception("二次验证失败: {}", e)
        raise


def get_verification_graph():
    """构建二次验证的 LangGraph 工作流"""

    graph = StateGraph(VerificationState)

    # 添加节点
    graph.add_node("verify_conflicts", node_verify_conflicts)

    # 添加边
    graph.add_edge(START, "verify_conflicts")
    graph.add_edge("verify_conflicts", END)

    return graph.compile()


verification_graph = get_verification_graph()
