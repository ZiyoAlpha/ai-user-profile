import operator
from typing import Annotated

from pydantic import BaseModel, Field


class InfoPoint(BaseModel):
    """行为日志抽取出的单条行为信息点。"""

    title: str = Field(..., description="标题")
    time: str = Field(None, description="用户表达的语义时间")
    data_time: str = Field(..., description="信息点发生时间 yyyy-MM-dd HH:mm:ss")
    location: str = Field(..., description="地点")
    information_point: str = Field(..., description="信息点")
    scene_category: str = Field(..., description="场景分类")  # 业务场景属于哪类
    scene: str = Field(..., description="场景")  # 业务场景
    info_categories: list[str] = Field(..., description="信息点分类列表")  # 在该场景中表达的关键信息类型
    fact: str = Field(..., description="事实信息")
    emotion: str = Field(..., description="情绪")
    information_point_accuracy: str = Field(..., description="准确度")
    source: str = Field(None, description="信息点来源")


class AllSummaryDemographics(BaseModel):
    """全量用户画像中的基本属性与背景。"""

    basic_info: str = Field(..., description="用户的基本信息,如年龄、城市、身份等")
    consumption_ability: str = Field(..., description="基于消费数据评估其客单价承受能力")
    family_status: str = Field(..., description="家庭状态")
    asset_situation: str = Field(..., description="资产情况")
    lifestyle: str = Field(..., description="生活态度")


class AllSummaryMotivations(BaseModel):
    """全量用户画像中的学习动机与目标。"""

    core_needs: str = Field(..., description="核心诉求：为什么来学习，要解决什么具体问题")
    pain_points: str = Field(..., description="痛点分析：在聊天或问卷中流露出的主要担忧与痛点")
    learning_style: str = Field(..., description="对上课内容的风格的期待")


class AllSummaryBehavioralPatterns(BaseModel):
    """全量用户画像中的行为特征与习惯。"""

    learning_style: str = Field(..., description="学习风格，如碎片化学习、晚间活跃、依赖督促等")
    interaction_preference: str = Field(..., description="互动偏好，如喜欢提问、潜水者或反馈积极")


class AllSummaryPsychologicalPortrait(BaseModel):
    """全量用户画像中的心理状态与情感倾向。"""

    description: str = Field(..., description="基于 emotion 等字段对用户心理底色的整体描述")


class AllSummaryActionableInsights(BaseModel):
    """全量用户画像中的运营/教学建议。"""

    conversion_renewal: str = Field(..., description="转化/续费建议：如何触达用户更容易付费")
    service_focus: str = Field(..., description="服务重点：助教或老师在服务时需要特别关注的要点")


class AllSummaryOutput(BaseModel):
    """多源数据汇总后的用户画像侧写报告结构化输出。"""

    tags: list[str] = Field(..., description="核心画像标签列表，通常为5个关键词")
    demographics: AllSummaryDemographics = Field(..., description="基本属性与背景")
    motivations: AllSummaryMotivations = Field(..., description="学习动机与目标")
    behavioral_patterns: AllSummaryBehavioralPatterns = Field(..., description="行为特征与习惯")
    psychological_portrait: AllSummaryPsychologicalPortrait = Field(..., description="心理状态与情感倾向")
    actionable_insights: AllSummaryActionableInsights = Field(..., description="运营/教学建议")
    summary: str = Field(..., description="基于以上分析的整体画像和主要特征描述")

    level: str = Field(None, description="用户5A阶段,O：代表机会人群，5A：分别代表了解、吸引、种草、购买、复购")
    evidence: list[str] = Field(None, description="5A阶段诊断依据")


class KeyEventInsight(BaseModel):
    """关键时间点与行为洞察。"""

    time_point: str = Field(..., description="时间点")
    key_behavior: str = Field(..., description="关键行为")
    category: str = Field(..., description="类别")
    insight: str = Field(..., description="洞察内容")


KeyEventInsights = list[KeyEventInsight]


class OperationPlan(BaseModel):
    """用户运营方案。"""

    conversion_opportunity: list[str] = Field(..., description="转化机会")
    experience_improvement: list[str] = Field(..., description="体验优化点")
    risk_warnings: list[str] = Field(..., description="风险预警")
    content_strategy: list[str] = Field(..., description="内容策略")
    communication_strategy: list[str] = Field(..., description="沟通策略")
    incentive_strategy: list[str] = Field(..., description="激励策略")


class UserInsightState(BaseModel):
    """用户个人档案洞察agent的 State 定义。"""

    # 输入：来自上一阶段分析的多源信息点
    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(None, description="信息点列表")

    panorama_profile: AllSummaryOutput | None = Field(None, description="用户全景画像")
    journey_review: KeyEventInsights | None = Field(None, description="用户旅程回顾与关键事件洞察")
    operation_plan: OperationPlan | None = Field(None, description="用户运营方案")

    total_cost: Annotated[float, operator.add] = Field(0.0, description="信息点分析总计花费")


class UserInsightInput(BaseModel):
    """二次画像与机会洞察工作流的 Input 定义。"""

    user_id: str = Field(..., description="用户ID")
    info_points: list[InfoPoint] = Field(default=[], description="信息点列表")


class UserInsightOutput(BaseModel):
    """用户画像与机会洞察分析状态。"""

    user_id: str = Field(..., description="用户ID")
    panorama_profile: AllSummaryOutput | None = Field(None, description="用户全景画像")
    journey_review: KeyEventInsights | None = Field(None, description="用户旅程回顾与关键事件洞察")
    operation_plan: OperationPlan | None = Field(None, description="用户运营方案")
