import asyncio
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from loguru import logger
from pydantic import BaseModel, Field

from app.agent.constant import (
    MAX_BEHAVIOR_SLICE_WORDS,
    MAX_CHAT_SLICE_WORDS,
    MAX_QUESTIONNAIRE_SLICE_WORDS,
    DataSource,
)
from app.agent.info_points.data_process import (
    extract_basic_info_summary,
    extract_behavior_summary,
    extract_consumption_summary,
    handle_user_chat_history,
)
from app.agent.info_points.prompt import (
    get_chat_summary_prompt,
    get_extract_behavior_info_prompt,
    get_questionnaire_summary_prompt,
)
from app.agent.info_points.schema import (
    InfoPoint,
    UserInfoPointsState,
    UserInfoPointsStateOutput,
)
from app.agent.info_points.util import async_timer, process_slices_concurrently, slice_records_to_json


class ChatSummaryResponse(BaseModel):
    """聊天记录分析的响应模型"""

    summary: list[InfoPoint] = Field(..., description="信息点列表")


class QuestionnaireSummaryResponse(BaseModel):
    """问卷分析的响应模型"""

    summary: list[InfoPoint] = Field(..., description="信息点列表")


model_name = "qwen-plus"


def add_data_to_info_points(
    info_points: list[InfoPoint],
    data_source: str | None = None,
    time: str | None = None,
    location: str | None = None,
    emotion: str | None = None,
    information_point_accuracy: str | None = None,
) -> list[InfoPoint]:
    """为信息点添加来源字段"""
    for item in info_points:
        if data_source:
            item.source = data_source
        if time:
            item.time = time
        if location:
            item.location = location
        if emotion:
            item.emotion = emotion
        if information_point_accuracy:
            item.information_point_accuracy = information_point_accuracy
    return info_points


@async_timer("聊天记录分析")
async def node_analyze_chat(state: UserInfoPointsState) -> dict[str, Any]:
    """使用内置提示词分析聊天记录，生成结构化信息点列表"""

    chat_records = state.chat_records
    if not chat_records:
        logger.warning("用户聊天记录为空，跳过分析")
        return {"chat_info_points": []}

    logger.info("开始分析聊天记录，共有 {} 位老师参与", len(chat_records))

    chat_slices = []
    for item in chat_records:
        chat_snippets = item.chat_snippets
        # 调用 handle_user_chat_history 处理用户聊天记录
        slices = handle_user_chat_history(chat_snippets, max_chars=MAX_CHAT_SLICE_WORDS, context_overlap=2)
        if slices:
            chat_slices.extend(slices)

    if not chat_slices:
        logger.warning("无有效的聊天记录")
        return {"chat_info_points": []}

    total_slices = len(chat_slices)
    logger.info("用户聊天记录拆分成 {} 个批次，并行处理", total_slices)

    try:
        all_results, cost = await process_slices_concurrently(
            slices=chat_slices,
            prompt_func=get_chat_summary_prompt,
            response_model=ChatSummaryResponse,
            model_name=model_name,
            result_converter=lambda chat_summary: add_data_to_info_points(
                chat_summary.summary, data_source=DataSource.CHAT_LOGS.value
            ),
        )

        logger.info("所有聊天记录处理完成，共提取 {} 个信息点，总计花费 {} 元", len(all_results), cost)

        return {
            "chat_info_points": all_results,
            "total_cost": cost,
        }
    except Exception as e:  # 注意：使用 except*
        logger.exception("聊天记录提取信息点失败: {}", e)
        raise


@async_timer("问卷分析")
async def node_analyze_questionnaire(state: UserInfoPointsState) -> list[InfoPoint]:
    """使用内置提示词分析问卷数据，生成信息点列表"""

    questionnaire_data = state.questionnaire_data
    if not questionnaire_data:
        logger.warning("用户问卷数据为空，跳过分析")
        return {"questionnaire_info_points": []}

    logger.info("开始分析问卷数据，问卷数量: {}", len(questionnaire_data))
    try:
        # 切片处理，问卷通常独立，不需要上下文重叠
        questionnaire_data = [
            {"T": q.data_time, "Q": q.question_title, "A": q.answer_content} for q in questionnaire_data
        ]
        slices = slice_records_to_json(questionnaire_data, max_chars=MAX_QUESTIONNAIRE_SLICE_WORDS, context_overlap=0)
        # 多个切片，异步并行处理
        logger.info("问卷数据拆分成 {} 个批次，并行处理", len(slices))
        all_results, cost = await process_slices_concurrently(
            slices=slices,
            prompt_func=get_questionnaire_summary_prompt,
            response_model=QuestionnaireSummaryResponse,
            model_name=model_name,
            result_converter=lambda questionnaire_summary: add_data_to_info_points(
                questionnaire_summary.summary,
                data_source=DataSource.SURVEY.value,
                time="未提及",
                location="未提及",
                emotion="中性",
                information_point_accuracy="高",
            ),
        )
        logger.info("问卷数据处理完成，共提取 {} 个信息点，总计花费 {} 元", len(all_results), cost)
        return {
            "questionnaire_info_points": all_results,
            "total_cost": cost,
        }

    except Exception as e:  # 注意：使用 except*
        logger.exception("问卷数据提取信息点失败: {}", e)
        raise


@async_timer("行为分析")
async def node_analyze_behavior(state: UserInfoPointsState) -> dict[str, Any]:
    """使用行为 Agent 分析用户行为日志，生成结构化信息点"""

    raw_behaviors = state.behavior_points
    if not raw_behaviors:
        logger.warning("用户行为数据为空，跳过分析")
        return {"behavior_info_points": []}

    logger.info("开始分析行为数据，用户行为数量: {}", len(raw_behaviors))
    try:
        # 精炼行为数据
        behaviors = extract_behavior_summary(raw_behaviors)
        # 行为数据切片
        slices = slice_records_to_json(behaviors, max_chars=MAX_BEHAVIOR_SLICE_WORDS, context_overlap=0)
        # 多个切片，异步并行处理
        logger.info("行为数据拆分成 {} 个批次，并行处理", len(slices))
        all_results, cost = await process_slices_concurrently(
            slices=slices,
            prompt_func=get_extract_behavior_info_prompt,
            response_model=list[InfoPoint],
            model_name=model_name,
            result_converter=lambda info_points: add_data_to_info_points(
                info_points, data_source=DataSource.BEHAVIOR_DATA.value, location="未提及"
            ),
        )
        # 特殊处理
        if all_results:
            for info_point in all_results:
                info_point.time = info_point.data_time if info_point.data_time else "未提及"
        logger.info("行为数据处理完成，共提取 {} 个信息点，总计花费 {} 元", len(all_results), cost)
        return {"behavior_info_points": all_results, "total_cost": cost}
    except Exception as e:
        logger.exception("行为数据分析失败: {}", e)
        raise


@async_timer("基础信息分析")
async def node_analyze_basic_info(state: UserInfoPointsState) -> dict[str, Any]:
    """处理用户基础信息，生成结构化信息点。"""

    basic_info = state.basic_info
    if not basic_info:
        logger.warning("用户基础信息为空，跳过分析")
        return {
            "basic_info_points": [],
        }

    basic_info_points = extract_basic_info_summary(basic_info)

    logger.info("基础信息分析完成，信息点数量: {}", len(basic_info_points))

    return {
        "basic_info_points": basic_info_points,
    }


@async_timer("消费分析")
async def node_analyze_consumption(state: UserInfoPointsState) -> dict[str, Any]:
    """处理用户消费数据，生成结构化信息点。"""

    consumption_data = state.consumption_data
    if not consumption_data:
        logger.warning("用户消费数据为空，跳过分析")
        return {"consumption_info_points": []}

    consumption_info_points = extract_consumption_summary(consumption_data)

    logger.info("消费数据分析完成，信息点数量: {}", len(consumption_info_points))

    return {
        "consumption_info_points": consumption_info_points,
    }


def get_user_info_points_graph():
    """构建多源数据统一分析的 LangGraph 工作流。"""

    graph = StateGraph(UserInfoPointsState)

    graph.add_node("analyze_basic_info", node_analyze_basic_info)
    graph.add_node("analyze_chat", node_analyze_chat)
    graph.add_node("analyze_questionnaire", node_analyze_questionnaire)
    graph.add_node("analyze_behavior", node_analyze_behavior)
    graph.add_node("analyze_consumption", node_analyze_consumption)

    graph.add_edge(START, "analyze_basic_info")
    graph.add_edge(START, "analyze_chat")
    graph.add_edge(START, "analyze_questionnaire")
    graph.add_edge(START, "analyze_behavior")
    graph.add_edge(START, "analyze_consumption")

    graph.add_edge("analyze_consumption", END)
    graph.add_edge("analyze_basic_info", END)
    graph.add_edge("analyze_behavior", END)
    graph.add_edge("analyze_questionnaire", END)
    graph.add_edge("analyze_chat", END)

    return graph.compile()


user_info_points_graph = get_user_info_points_graph()


async def analyze_user_info_points(state: dict) -> UserInfoPointsStateOutput:
    """分析用户多源数据，生成结构化信息点。"""

    response = await user_info_points_graph.ainvoke(state)

    output = UserInfoPointsStateOutput(
        user_id=response.get("user_id") or "",
        basic_info_points=response.get("basic_info_points") or [],
        chat_info_points=response.get("chat_info_points") or [],
        questionnaire_info_points=response.get("questionnaire_info_points") or [],
        behavior_info_points=response.get("behavior_info_points") or [],
        consumption_info_points=response.get("consumption_info_points") or [],
    )

    logger.info("用户{}信息点提取完成，总费用：{}元", response.get("user_id", ""), response.get("total_cost", 0))
    logger.opt(lazy=True).debug(
        "用户{}信息点提取结果：{}",
        lambda: response.get("user_id", ""),
        lambda: json.dumps(output.model_dump(), ensure_ascii=False)[-500:],
    )
    return output.model_dump()


if __name__ == "__main__":
    response = asyncio.run(
        analyze_user_info_points(
            {
                "user_id": "12345",
                "chat_records": [
                    {
                        "teacher_id": "67890",
                        "messages": [
                            {
                                "msg_id": "12345",
                                "role": "学员",
                                "msg_type": "text",
                                "content": "你好,我报名主要是为了学习Python",
                                "time": "2023-04-01 10:00:00",
                            },
                            {
                                "msg_id": "67890",
                                "role": "老师",
                                "msg_type": "text",
                                "content": "你好！",
                                "time": "2023-04-01 10:01:00",
                            },
                        ],
                    }
                ],
                "basic_info": {
                    "sex_zh": "男",
                    "age_zh": "20-25",
                    "growth_level": "S",
                    "city": "北京",
                    "city_level": "一线城市",
                    "model_brand": "品牌",
                    "model_name": "型号",
                    "model_price": "价格区间",
                    "first_ass_channel": "渠道",
                },
                "consumption_data": [
                    {
                        "course_name": "Python入门",
                        "course_type": "正式营",
                        "order_time": "2023-04-01",
                        "order_amount": "10000",
                        "payment_status": "已支付",
                        "purchase_category": "课程",
                        "course_grade": "入门级",
                        "course_sub_type": "Python",
                        "lead_level": "S",
                    },
                ],
                "questionnaire_data": [
                    {
                        "question_title": "你对Python的兴趣如何？",
                        "answer_content": "非常感兴趣",
                    },
                    {
                        "question_title": "你对Python的掌握程度如何？",
                        "answer_content": "还行",
                    },
                ],
                "behavior_points": [
                    {
                        "date": "2023-04-01",
                        "device_brand": "品牌",
                        "device_model": "型号",
                        "trigger_time": "2023-04-01 10:00:00",
                        "event_name": "报名Python入门课程",
                        "page_name": "",
                        "pv_duration": "10",
                        "country": "中国",
                        "province": "北京",
                        "city": "北京",
                    },
                    {
                        "city": "石家庄",
                        "country": "中国",
                        "date": "2025-12-13",
                        "device_brand": "Unknown",
                        "event_name": "浏览//financial/experience-finance-random-ed39ec25-caa2-4a79-845b-e977a206ec2e",
                        "extra": '{"商品ID":82543754222,"显示价格":"4380.00","商品类型":"轻课"}',
                        "page_name": "28天多维清通非遗传承营",
                        "province": "河北",
                        "pv_duration": "11",
                        "trigger_time": "2025-12-13 08:41:34",
                    },
                    {
                        "city": "石家庄",
                        "country": "中国",
                        "date": "2025-12-13",
                        "device_brand": "Unknown",
                        "event_name": "浏览//financial/experience-finance-random-6bd268dc-f994-47cd-9a9d-a6c6f7715d76",
                        "extra": '{"商品ID":82543754222,"显示价格":"4380.00","商品类型":"轻课"}',
                        "page_name": "28天多维清通非遗传承营",
                        "province": "河北",
                        "pv_duration": "35",
                        "trigger_time": "2025-12-13 08:41:45",
                    },
                ],
            }
        )
    )
