import asyncio
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from loguru import logger

from app.agent.constant import PRICE_BASE_LINE, CoursePayStatus, DataSource, UserLevel
from app.agent.user_insight.prompt import (
    get_all_summary_prompt,
    get_key_event_insights_prompt,
    get_opportunity_risk_prompt,
)
from app.agent.user_insight.schema import (
    AllSummaryOutput,
    InfoPoint,
    KeyEventInsights,
    OperationPlan,
    UserInsightOutput,
    UserInsightState,
)
from app.llm.llm_client import qwen_llm_client as llm_client

model_name = "qwen3-max-2026-01-23"


def info2dict(obj: list[InfoPoint]) -> list[dict[str, Any]]:
    all_info_points = []
    for item in obj:
        all_info_points.append(item.model_dump())
    return all_info_points


def filter_info_points(obj: list[InfoPoint]) -> list[dict[str, Any]]:
    all_info_points = []
    new_item_dict = None
    # logger.debug("信息点: {}", obj)
    for item in obj:
        if item.get("source", None) == DataSource.CHAT_LOGS.value:
            new_item_dict = {
                k: v for k, v in item.items() if k not in DataSource.get_filter(DataSource.CHAT_LOGS) and v is not None
            }
        elif item.get("source", None) == DataSource.SURVEY.value:
            new_item_dict = {
                k: v for k, v in item.items() if k not in DataSource.get_filter(DataSource.SURVEY) and v is not None
            }
        elif item.get("source", None) == DataSource.BEHAVIOR_DATA.value:
            new_item_dict = {
                k: v
                for k, v in item.items()
                if k not in DataSource.get_filter(DataSource.BEHAVIOR_DATA) and v is not None
            }
        elif item.get("source", None) == DataSource.USER_INFO.value:
            new_item_dict = {
                k: v for k, v in item.items() if k not in DataSource.get_filter(DataSource.USER_INFO) and v is not None
            }
        elif item.get("source", None) == DataSource.CONSUMER_DATA.value:
            new_item_dict = {
                k: v
                for k, v in item.items()
                if k not in DataSource.get_filter(DataSource.CONSUMER_DATA) and v is not None
            }
        all_info_points.append(new_item_dict)
    # logger.debug("过滤后的信息点: {}", all_info_points)
    return all_info_points


# 用户5A阶段诊断
def get_user_level(info_points: list[InfoPoint]) -> tuple[str, list[str]]:
    consume_info_points = [item for item in info_points if item.source == DataSource.CONSUMER_DATA.value]

    # 正价课次数
    paid_course_count = 0
    evidence = []
    evidence_A3 = []
    for item in consume_info_points:
        # 参考消费信息点生成过程，解析出消费价格。 格式 xxx支付金额 {amount} 元,从中提取出金额
        amount = item.information_point.split("支付金额")[1].split("元")[0]
        # 提取支付状态，格式 支付状态：{status}
        status = item.information_point.split("支付状态：")[1]
        # 提取课程名称， 格式 购买了《{course_name}》
        course_name = item.information_point.split("购买了《")[1].split("》")[0]
        if status.startswith(CoursePayStatus.PAID.value):
            evidence_A3.append(f"{item.time}参加了课程“{course_name}”")
        if float(amount) >= PRICE_BASE_LINE and status.startswith(CoursePayStatus.PAID.value):
            paid_course_count += 1
            evidence.append(f"{item.time}支付{amount}元购买正式课程“{course_name}”")

    # 多次购买正价课 -> A5
    if paid_course_count > 1:
        return UserLevel.A5.value, evidence
    # 购买一次正价课 -> A4
    if paid_course_count > 0:
        return UserLevel.A4.value, evidence
    # 购买过体验课程 -> A3 种草
    if len(consume_info_points) > 0 and len(evidence_A3) > 0:
        return UserLevel.A3.value, evidence_A3
    # 有行为信息（在平台活跃过） -> A2 吸引
    behavior_info_points = [item for item in info_points if item.source == DataSource.BEHAVIOR_DATA.value]
    if len(behavior_info_points) > 0:
        facts = [item.fact for item in behavior_info_points]
        behavior = f"用户被吸引进平台：{','.join(facts)}"
        return UserLevel.A2.value, [behavior]

    # 进入了平台，说明用户对平台有一定了解 -> A1 了解
    if len(info_points) > 0:
        facts = [item.fact for item in info_points if item.source == DataSource.USER_INFO.value]
        evi = f"用户对平台有一定了解但是没有买课，仅留下一些信息。{','.join(facts)}"
        return UserLevel.A1.value, [evi]

    # 没有任何信息（或者信息极少以至于没有形成信息点） -> O 机会人群
    return UserLevel.OPPORTUNITY.value, ["用户没有任何信息"]


async def node_generate_portrait(state: UserInsightState) -> dict[str, Any]:
    """使用 get_all_summary_prompt 生成全量用户画像。"""

    all_info_points = getattr(state, "info_points", [])
    level, evidence = get_user_level(all_info_points)
    all_info_points = info2dict(all_info_points)
    all_info_points = filter_info_points(all_info_points)

    prompt = get_all_summary_prompt(all_info_points)
    logger.debug("用户画像提示词长度: {}", len(prompt))

    summary, cost = await llm_client.call_structured(
        prompt,
        "",
        AllSummaryOutput,
        model_name=model_name,
        max_tokens=8192,
        enable_thinking=True,
    )
    summary.level = level
    summary.evidence = evidence

    logger.opt(lazy=True).debug("全量用户画像: {res}", res=lambda: json.dumps(summary.model_dump(), ensure_ascii=False))
    return {"panorama_profile": summary.model_dump(), "total_cost": cost}


async def node_extract_key_events(state: UserInsightState) -> dict[str, Any]:
    """识别关键时间点与行为洞察。"""

    all_info_points = getattr(state, "info_points", [])
    all_info_points = info2dict(all_info_points)
    all_info_points = filter_info_points(all_info_points)

    prompt = get_key_event_insights_prompt(all_info_points)
    logger.debug("关键事件提示词长度: {}", len(prompt))

    insights, cost = await llm_client.call_structured(
        prompt,
        "",
        response_model=KeyEventInsights,
        model_name=model_name,
        max_tokens=4096,
        enable_thinking=True,
    )

    logger.info("用户 {} 关键事件分析完成，共 {} 条", state.user_id, len(insights))

    logger.opt(lazy=True).debug(
        "关键事件分析结果: {res}", res=lambda: json.dumps(info2dict(insights), ensure_ascii=False)
    )
    return {"journey_review": info2dict(insights), "total_cost": cost}


async def node_analyze_opportunities(state: UserInsightState) -> dict[str, Any]:
    """生成转化机会 / 体验优化点 / 风险预警列表。"""

    all_info_points = getattr(state, "info_points", [])
    all_info_points = info2dict(all_info_points)
    all_info_points = filter_info_points(all_info_points)

    prompt = get_opportunity_risk_prompt(all_info_points)
    logger.debug("机会与风险提示词长度: {}", len(prompt))

    operationPlan, cost = await llm_client.call_structured(
        prompt,
        "",
        response_model=OperationPlan,
        model_name=model_name,
        max_tokens=4096,
        enable_thinking=True,
    )
    logger.info("用户 {} 机会与风险分析完成", state.user_id)
    logger.opt(lazy=True).debug(
        "用户 {uid} 机会与风险分析结果: {res}",
        uid=lambda: state.user_id,
        res=lambda: json.dumps(operationPlan.model_dump(), ensure_ascii=False),
    )
    return {"operation_plan": operationPlan.model_dump(), "total_cost": cost}


def get_user_insight_graph():
    """构建基于多源信息点的二次画像与机会洞察 LangGraph 工作流。"""

    graph = StateGraph(UserInsightState)

    graph.add_node("generate_portrait", node_generate_portrait)
    graph.add_node("extract_key_events", node_extract_key_events)
    graph.add_node("analyze_opportunities", node_analyze_opportunities)

    graph.add_edge(START, "generate_portrait")
    graph.add_edge(START, "extract_key_events")
    graph.add_edge(START, "analyze_opportunities")
    graph.add_edge("generate_portrait", END)
    graph.add_edge("extract_key_events", END)
    graph.add_edge("analyze_opportunities", END)

    return graph.compile()


user_insight_graph = get_user_insight_graph()


async def analyze_user_insight(state: dict) -> Any:
    """分析用户画像与机会洞察。"""

    if not state.get("info_points", None) or len(state.get("info_points", [])) == 0:
        logger.warning("用户 {} 无信息点", state.get("user_id"))
        return UserInsightOutput(
            user_id=state.get("user_id"),
            panorama_profile=None,
            journey_review=[],
            operation_plan={},
        ).model_dump()

    response = await user_insight_graph.ainvoke(state)
    logger.info("用户 {} 个人档案完成，总费用：{:.4f}元", response.get("user_id", ""), response.get("total_cost", 0))
    output = UserInsightOutput(
        user_id=response.get("user_id", ""),
        panorama_profile=response.get("panorama_profile", None),
        journey_review=response.get("journey_review", None),
        operation_plan=response.get("operation_plan", None),
    )
    return output.model_dump()


if __name__ == "__main__":
    result = asyncio.run(
        analyze_user_insight(
            {
                "user_id": "123456",
                "info_points": [
                    {
                        "title": "用户是一个60岁的老人",
                        "time": "2025-06-07 06:21:25",
                        "data_time": "2026-01-17 07:32:24",
                        "location": "上海",
                        "information_point": "用户是一个60岁的老人",
                        "info_categories": ["工作", "生活"],
                        "scene_category": "工作",
                        "scene": "用户档案",
                        "fact": "用户是一个60岁的老人",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "不了解迷罗老师",
                        "time": "未提及",
                        "data_time": "2026-01-17 18:08:25",
                        "location": "未提及",
                        "information_point": "此前未了解过迷罗老师",
                        "scene_category": "课前咨询",
                        "scene": "评估是否报名课程",
                        "info_categories": ["身份与背景信息"],
                        "fact": "老师：同学之前有了解过迷罗老师吗？；学员：没有。",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "因家中来客暂无法处理学习任务",
                        "time": "未提及",
                        "data_time": "2026-01-23 20:14:35",
                        "location": "家",
                        "information_point": "因家里来客人，暂时无法完成学习或打卡等任务",
                        "scene_category": "课中学习",
                        "scene": "与老师沟通学习安排",
                        "info_categories": ["时间与精力限制"],
                        "fact": "老师多次催促完成课程和打卡；学员：晚点，刚好家里来客人了。",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "否认头昏耳鸣症状",
                        "time": "未提及",
                        "data_time": "2026-01-19 11:22:58",
                        "location": "未提及",
                        "information_point": "表示自己没有头昏耳鸣的症状",
                        "scene_category": "课前咨询",
                        "scene": "配合老师进行体质自测与问题反馈",
                        "info_categories": ["身份与背景信息"],
                        "fact": "老师：您看完气血自测后，可以看下老师发的这张图片有哪些问题呢？可以将有的问题圈出给老师，老师帮您做下体质分析；学员：头昏耳鸣也不会",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "确认脸色一般属实",
                        "time": "未提及",
                        "data_time": "2026-01-19 11:26:14",
                        "location": "未提及",
                        "information_point": "承认自己脸色一般的情况是真实的",
                        "scene_category": "课前咨询",
                        "scene": "配合老师进行体质自测与问题反馈",
                        "info_categories": ["身份与背景信息"],
                        "fact": "老师：您看完气血自测后，可以看下老师发的这张图片有哪些问题呢？可以将有的问题圈出给老师，老师帮您做下体质分析；学员：我是脸色一般就是真的",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "否认存在焦虑情绪",
                        "time": "未提及",
                        "data_time": "2026-01-19 11:41:09",
                        "location": "未提及",
                        "information_point": "表示自己不会焦虑",
                        "scene_category": "课前咨询",
                        "scene": "配合老师进行体质自测与问题反馈",
                        "info_categories": ["身份与背景信息"],
                        "fact": "老师：您看完气血自测后，可以看下老师发的这张图片有哪些问题呢？可以将有的问题圈出给老师，老师帮您做下体质分析；学员：不会焦虑",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "完成早上打卡",
                        "time": "早上",
                        "data_time": "2026-01-22 09:39:03",
                        "location": "未提及",
                        "information_point": "告知老师已完成早上的练习打卡",
                        "scene_category": "课中学习",
                        "scene": "参与课程练习并完成打卡",
                        "info_categories": ["学习习惯偏好"],
                        "fact": "老师：🍀打卡模版🍀\n\n✅ 听课进度:已学完第二课\n✅ 练习时长:\n✅ 练习感受:\n\n早七直播早课带练：https://s.xingqudao.net/SOYdXc54；学员：早上打卡了",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "仅听课未练习",
                        "time": "昨天",
                        "data_time": "2026-01-22 10:32:16",
                        "location": "未提及",
                        "information_point": "说明昨天只听了课程但未进行练习",
                        "scene_category": "课中学习",
                        "scene": "参与课程学习但未完成练习",
                        "info_categories": ["时间与精力限制", "学习过程障碍"],
                        "fact": "老师：感觉到舒畅是因为咱们的气血被激活了，经络得到了疏通，这是好现象呢，但也说明您的气血不足，经络不畅；学员：昨天只听[捂脸]",
                        "emotion": "犹豫",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "计划补练课程",
                        "time": "等下（即将）",
                        "data_time": "2026-01-21 14:00:49",
                        "location": "未提及",
                        "information_point": "表示稍后会补上之前落下的练习",
                        "scene_category": "课中学习",
                        "scene": "计划补做课程练习",
                        "info_categories": ["学习动机波动", "时间与精力限制"],
                        "fact": "老师：陈萍璇同学咱们第二课直播结束了，今晚是【调养肝肾】的穴位按摩简单易学，您一定要抽时间试试看！！老师看您错过了很多内容[玫瑰]；学员：等下也要补起来",
                        "emotion": "急切",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "计划补练站桩",
                        "time": "未提及",
                        "data_time": "2026-01-21 14:00:49",
                        "location": "未提及",
                        "information_point": "表示稍后会补做阳明站桩练习",
                        "scene_category": "课中学习",
                        "scene": "参与课程打卡与练习",
                        "info_categories": ["学习习惯偏好", "学习动机波动"],
                        "fact": "老师：🍀打卡模版🍀\n\n✅练习动作：《阳明站桩，激活气血强心肺》\n✅练习时长：\n✅练习感受：\n\n阳明站桩早七点带练：https://s.xingqudao.net/SOYdXc59；学员：等下也要补起来",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                    {
                        "title": "自述体型中等",
                        "time": "未提及",
                        "data_time": "2026-01-19 11:55:35",
                        "location": "未提及",
                        "information_point": "说明自己肚腩不大，不属于偏瘦体型",
                        "scene_category": "课前咨询",
                        "scene": "提供身体状况信息用于体质分析",
                        "info_categories": ["身份与背景信息", "健康与安全风险"],
                        "fact": "老师：气多伤肝，引起肝气郁结，您情绪容易焦虑烦躁的情况会有吗？还有平时睡眠情况怎么样呢；学员：肚腩不会大，不算偏瘦",
                        "emotion": "中性",
                        "information_point_accuracy": "高",
                        "source": "聊天记录",
                    },
                ],
            }
        )
    )
    print(result)
