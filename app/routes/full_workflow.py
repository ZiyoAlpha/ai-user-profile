"""用户多源数据到画像洞察的完整工作流 API 路由。

该路由会先调用 multi_source Agent 抽取多源信息点，再调用 user_insight Agent 生成用户画像与机会洞察。
"""

from typing import Any

from fastapi import APIRouter
from loguru import logger
from pydantic import BaseModel, Field

from app.schema.response import Response, success
from app.workflow import full_user_analysis_graph

router = APIRouter(prefix="/full-user-analysis", tags=["用户全链路分析"])


class FullUserAnalysisRequest(BaseModel):
    """完整工作流分析请求：输入原始多源数据。"""

    user_id: str = Field(..., description="用户ID")
    basic_info: dict[str, Any] = Field(default_factory=dict, description="用户基础信息字典")
    chat_records: list[dict[str, Any]] = Field(default_factory=list, description="聊天记录列表")
    behavior_points: dict[str, Any] = Field(default_factory=dict, description="行为数据总结")
    questionnaire_data: list[dict[str, Any]] = Field(default_factory=list, description="问卷数据列表")
    consumption_data: Any = Field(default=None, description="消费数据DataFrame或列表")


class AllSummaryDemographics(BaseModel):
    """用户画像 - 基本属性与背景"""

    basic_info: str = Field(..., description="基本信息")
    consumption_ability: str = Field(..., description="消费能力")
    family_status: str = Field(..., description="家庭状态")
    asset_situation: str = Field(..., description="资产情况")
    lifestyle: str = Field(..., description="生活态度")


class AllSummaryMotivations(BaseModel):
    """用户画像 - 学习动机与目标"""

    core_needs: str = Field(..., description="核心诉求")
    pain_points: str = Field(..., description="痛点分析")
    learning_style: str = Field(..., description="学习风格期待")


class AllSummaryBehavioralPatterns(BaseModel):
    """用户画像 - 行为特征与习惯"""

    learning_style: str = Field(..., description="学习风格")
    interaction_preference: str = Field(..., description="互动偏好")


class AllSummaryPsychologicalPortrait(BaseModel):
    """用户画像 - 心理状态与情感倾向"""

    description: str = Field(..., description="心理底色描述")


class AllSummaryActionableInsights(BaseModel):
    """用户画像 - 运营/教学建议"""

    conversion_renewal: str = Field(..., description="转化/续费建议")
    service_focus: str = Field(..., description="服务重点")


class AllSummary(BaseModel):
    """全量用户画像侧写报告"""

    tags: list[str] = Field(..., description="核心画像标签列表")
    demographics: AllSummaryDemographics = Field(..., description="基本属性与背景")
    motivations: AllSummaryMotivations = Field(..., description="学习动机与目标")
    behavioral_patterns: AllSummaryBehavioralPatterns = Field(..., description="行为特征与习惯")
    psychological_portrait: AllSummaryPsychologicalPortrait = Field(..., description="心理状态与情感倾向")
    actionable_insights: AllSummaryActionableInsights = Field(..., description="运营/教学建议")
    level: str = Field(..., description="用户等级(O/5A)")
    summary: str = Field(..., description="整体画像描述")


class KeyEventInsight(BaseModel):
    """关键时间点与行为洞察"""

    time_point: str = Field(..., description="时间点")
    key_behavior: str = Field(..., description="关键行为")
    category: str = Field(..., description="分类")
    insight: str = Field(..., description="洞察")


class OpportunityRiskItem(BaseModel):
    """转化机会 / 体验优化点 / 风险预警"""

    type: str = Field(..., description="类型: 转化机会/体验优化点/风险预警")
    content: list[str] = Field(..., description="具体内容列表")


class FullUserAnalysisResponse(BaseModel):
    """完整工作流分析响应：包含画像与机会洞察，以及中间结果保存路径。"""

    user_id: str = Field(..., description="用户ID")
    all_summary: AllSummary | None = Field(None, description="用户画像侧写报告")
    key_event_insights: list[KeyEventInsight] = Field(default_factory=list, description="关键事件洞察列表")
    opportunity_risk_items: list[OpportunityRiskItem] = Field(default_factory=list, description="机会风险项列表")
    multi_source_save_path: str = Field(default="", description="多源信息点 CSV 保存路径")
    user_insight_save_path: str = Field(default="", description="画像与洞察 JSON 保存路径")


@router.post("/analyze", response_model=Response[FullUserAnalysisResponse])
async def analyze_full_user_workflow(request: FullUserAnalysisRequest):
    """用户多源数据到画像洞察的完整分析入口。"""

    try:
        logger.info(f"开始完整分析用户 {request.user_id} 的多源数据与画像洞察")

        # 构造完整工作流输入
        workflow_input = {
            "user_id": request.user_id,
            "basic_info": request.basic_info,
            "chat_records": request.chat_records,
            "behavior_points": request.behavior_points,
            "questionnaire_data": request.questionnaire_data,
            "consumption_data": request.consumption_data,
        }

        # 调用完整工作流 LangGraph
        analysis_result = await full_user_analysis_graph.ainvoke(workflow_input)

        # 构造响应 - 转换画像对象
        all_summary_obj = analysis_result.get("all_summary")
        all_summary = None
        if all_summary_obj and hasattr(all_summary_obj, "demographics") and all_summary_obj.demographics:
            try:
                all_summary = AllSummary(
                    tags=all_summary_obj.tags,
                    demographics=AllSummaryDemographics(**all_summary_obj.demographics.model_dump()),
                    motivations=AllSummaryMotivations(**all_summary_obj.motivations.model_dump()),
                    behavioral_patterns=AllSummaryBehavioralPatterns(
                        **all_summary_obj.behavioral_patterns.model_dump()
                    ),
                    psychological_portrait=AllSummaryPsychologicalPortrait(
                        **all_summary_obj.psychological_portrait.model_dump()
                    ),
                    actionable_insights=AllSummaryActionableInsights(
                        **all_summary_obj.actionable_insights.model_dump()
                    ),
                    level=all_summary_obj.level,
                    summary=all_summary_obj.summary,
                )
            except (AttributeError, TypeError) as e:
                logger.warning(f"用户 {request.user_id} 画像对象转换失败，可能信息不足: {e}")
                all_summary = None

        # 转换关键事件洞察
        key_event_insights = [
            KeyEventInsight(
                time_point=item.time_point,
                key_behavior=item.key_behavior,
                category=item.category,
                insight=item.insight,
            )
            for item in analysis_result.get("key_event_insights", [])
        ]

        # 转换机会风险项
        opportunity_risk_items = [
            OpportunityRiskItem(type=item.type, content=item.content)
            for item in analysis_result.get("opportunity_risk_items", [])
        ]

        response_data = FullUserAnalysisResponse(
            user_id=analysis_result.get("user_id", request.user_id),
            all_summary=all_summary,
            key_event_insights=key_event_insights,
            opportunity_risk_items=opportunity_risk_items,
            multi_source_save_path=analysis_result.get("multi_source_save_path", ""),
            user_insight_save_path=analysis_result.get("user_insight_save_path", ""),
        )

        logger.info(
            f"用户 {request.user_id} 完整分析完成 - "
            f"画像标签({len(response_data.all_summary.tags) if response_data.all_summary else 0}) "
            f"关键事件({len(response_data.key_event_insights)}) "
            f"机会风险({len(response_data.opportunity_risk_items)})"
        )

        return success(data=response_data, message="分析成功")

    except Exception as e:
        logger.error(f"用户 {request.user_id} 完整工作流分析失败: {e!s}")
        raise
