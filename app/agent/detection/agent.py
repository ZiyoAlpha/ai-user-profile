"""
档案一致性检测 Agent

用于判断生成的用户档案 (AllSummaryOutput) 与用户全量信息点 (list[InfoPoint]) 是否一致
"""

import asyncio
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from loguru import logger

from app.agent.detection.prompt import get_consistency_detection_prompt
from app.agent.detection.schema import (
    ConsistencyDetectionOutput,
    ConsistencyDetectionResult,
    ConsistencyDetectionState,
)
from app.agent.info_points.util import async_timer
# from app.llm.llm_client import qwen_llm_client
from app.llm.llm_client import doubao_llm_client as llm_client

# model_name = "qwen-plus"
model_name = "doubao-seed-2-0-pro-260215"
# model_name = "doubao-seed-1-8-251228"


@async_timer("档案一致性检测")
async def node_detect_consistency(state: ConsistencyDetectionState) -> dict[str, Any]:
    """检测档案与全量信息点的一致性"""

    info_points = state.info_points
    generated_profile = state.generated_profile

    logger.info("开始档案一致性检测，用户ID: {}，信息点数量: {}", state.user_id, len(info_points))

    try:
        # 将信息点列表转换为精简的 JSON 字符串（只保留核心字段，避免 token 超限）
        # fact 字段截断到 200 字符，避免过长原始文本消耗输入 token
        
        info_points_simplified = [
            {
                "title": ip.title,
                "information_point": ip.information_point,
                "fact": ip.fact[:100] if ip.fact and len(ip.fact) > 100 else ip.fact,
                "scene_category": ip.scene_category,
                "source": ip.source if ip.source != '行为数据' else '',
            }
            for ip in info_points
        ]
        info_points_str = json.dumps(info_points_simplified, ensure_ascii=False)
        profile_str = json.dumps(generated_profile.model_dump(), ensure_ascii=False)

        prompt = get_consistency_detection_prompt(
            info_points=info_points_str,
            generated_profile=profile_str,
        )
        logger.debug("提示词长度: {}", len(prompt))
        response, cost = await llm_client.call_structured(
            prompt,
            "",
            ConsistencyDetectionResult,
            model_name=model_name,
            temperature=0.2,
            max_tokens=8192,
        )

        logger.info("档案一致性检测完成，结论: {}，花费: {}元", response.conclusion, cost)

        # 构建检测结果
        detection_result = ConsistencyDetectionOutput(
            user_id=state.user_id,
            result=ConsistencyDetectionResult(
                conclusion=response.conclusion,
                factual_conflicts=response.factual_conflicts,
                # hallucinations=response.hallucinations,
                # omissions=response.omissions,
                # suggestions=response.suggestions,
            ),
        )

        return {
            "detection_result": detection_result,
            "total_cost": cost,
        }
    except Exception as e:
        logger.exception("档案一致性检测失败: {}", e)
        raise


def get_consistency_detection_graph():
    """构建档案一致性检测的 LangGraph 工作流"""

    graph = StateGraph(ConsistencyDetectionState)

    # 添加节点
    graph.add_node("detect_consistency", node_detect_consistency)

    # 添加边
    graph.add_edge(START, "detect_consistency")
    graph.add_edge("detect_consistency", END)

    return graph.compile()


consistency_detection_graph = get_consistency_detection_graph()
