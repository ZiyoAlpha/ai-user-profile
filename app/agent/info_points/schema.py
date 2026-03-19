import operator
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator


class UserBasicInfo(BaseModel):
    sex_zh: str | None = Field(None, description="性别（中文）")
    age_zh: str | None = Field(None, description="年龄段（中文）")
    growth_level: str | None = Field(None, description="会员等级")
    city: str | None = Field(None, description="城市")
    city_level: str | None = Field(None, description="城市等级")

    model_brand: str | None = Field(None, description="设备品牌")
    model_name: str | None = Field(None, description="设备型号")
    model_price: str | None = Field(None, description="设备价格区间")

    first_ass_channel: str | None = Field(None, description="首次归因渠道")
    data_time: str = Field(None, description="数据时间")


class ChatMessage(BaseModel):
    """消息结构体"""

    role: Literal["用户", "老师", "system"] = Field(..., description="消息角色")
    msg_type: str = Field(..., description="消息类型")
    content: str = Field(..., description="消息内容")
    time: str = Field(..., description="消息时间，格式如 '2024-01-01 10:00:00'")


class ChatSnippet(BaseModel):
    """会话片段"""

    messages: list[ChatMessage] = Field(..., description="消息列表")


class ChatConversation(BaseModel):
    """消息列表"""

    teacher_id: str = Field(..., description="销售老师企微ID，可选字段")
    chat_snippets: list[ChatSnippet] = Field(..., description="会话片段列表")


class EventLog(BaseModel):
    date: str = Field(..., description="日期 yyyy-MM-dd")
    device_brand: str | None = Field(None, description="设备品牌")
    device_model: str | None = Field(None, description="设备型号")
    trigger_time: str = Field(..., description="触发时间 yyyy-MM-dd HH:mm:ss")
    event_name: str = Field(..., description="事件名称")
    page_name: str | None = Field(None, description="页面名称")
    pv_duration: str | None = Field(None, description="页面停留时长 s")
    country: str | None = Field(None, description="国家")
    province: str | None = Field(None, description="省份")
    city: str | None = Field(None, description="城市")
    extra: str | None = Field(None, description="行为详细参数")


class QuestionnaireData(BaseModel):
    question_title: str = Field(..., description="问题标题")
    answer_content: str = Field(..., description="答案内容")
    data_time: str = Field(..., description="数据时间 yyyy-MM-dd HH:mm:ss")


class ConsumptionData(BaseModel):
    course_name: str = Field(..., description="购买课程名称")
    course_type: str | None = Field(None, description="课程类型")
    lead_level: str | None = Field(None, description="线索等级")
    order_time: str = Field(..., description="下单时间")
    order_amount: str = Field(..., description="订单金额（分）")
    purchase_category: str = Field(..., description="购买类目")
    course_grade: str | None = Field(None, description="课程阶数")
    course_sub_type: str | None = Field(None, description="课程子类型")
    payment_status: str = Field(..., description="支付状态")
    data_time: str = Field(..., description="数据时间")


class InfoPoint(BaseModel):
    """行为日志抽取出的单条行为信息点。"""

    title: str = Field(..., description="标题")
    time: str = Field(None, description="用户表达的语义时间")
    data_time: str = Field(None, description="信息点发生时间 yyyy-MM-dd HH:mm:ss")
    location: str = Field(None, description="地点")
    information_point: str = Field(..., description="信息点")
    scene_category: str = Field(..., description="场景分类")  # 业务场景属于哪类
    scene: str = Field(..., description="场景")  # 业务场景
    info_categories: list[str] = Field(..., description="信息点分类列表")  # 在该场景中表达的关键信息类型
    fact: str = Field(..., description="事实信息")
    emotion: str = Field(None, description="情绪")
    information_point_accuracy: str = Field(None, description="准确度")
    source: str = Field(None, description="信息点来源")

    @field_validator("data_time")
    @classmethod
    def validate_data_time(cls, v):
        if v is None:
            return v
        try:
            datetime.strptime(v, "%Y-%m-%d %H:%M:%S")
            return v
        except ValueError:
            raise ValueError("data_time 必须符合格式: yyyy-MM-dd HH:mm:ss") from None


class UserInfoPointsState(BaseModel):
    """用户信息点分析的 State 定义。

    输入字段：
        - user_id: 用户ID
        - chat_records: 原始聊天记录列表（来自 Excel 的记录列表）
        - questionnaire_data: 原始问卷记录列表
        - behavior_points: 行为摘要字典，由 extract_behavior_summary 生成
        - basic_info: 用户基础信息字典
        - consumption_data: 消费数据 DataFrame 或 记录列表

    输出字段：
        - chat_info_points: 聊天记录结构化信息点列表
        - questionnaire_info_points: 问卷结构化信息点列表
        - behavior_info_points: 行为数据结构化信息点列表
        - basic_info_points: 基础信息结构化信息点列表
        - consumption_info_points: 消费数据结构化信息点列表
        - total_cost: 信息点分析总计花费
    """

    user_id: str = Field(..., description="用户ID")
    basic_info: UserBasicInfo | None = Field(None, description="用户基础信息字典")
    chat_records: list[ChatConversation] | None = Field(default=None, description="聊天记录列表")
    behavior_points: list[EventLog] | None = Field(default=None, description="行为数据列表")
    questionnaire_data: list[QuestionnaireData] | None = Field(default=None, description="问卷数据列表")
    consumption_data: list[ConsumptionData] | None = Field(default=None, description="消费数据列表")

    chat_info_points: list[InfoPoint] = Field(None, description="聊天记录结构化信息点列表")
    questionnaire_info_points: list[InfoPoint] = Field(None, description="问卷结构化信息点列表")
    behavior_info_points: list[InfoPoint] = Field(None, description="行为数据结构化信息点列表")
    basic_info_points: list[InfoPoint] = Field(None, description="基础信息结构化信息点列表")
    consumption_info_points: list[InfoPoint] = Field(None, description="消费数据结构化信息点列表")

    total_cost: Annotated[float, operator.add] = Field(0.0, description="信息点分析总计花费")


class UserInfoPointsStateInput(BaseModel):
    """多源用户画像分析的输入参数。"""

    user_id: str = Field(..., description="用户ID")
    chat_records: list[ChatConversation] = Field(..., description="原始聊天记录列表")
    questionnaire_data: list[QuestionnaireData] = Field(..., description="原始问卷记录列表")
    behavior_points: list[EventLog] = Field(..., description="行为摘要字典")
    basic_info: UserBasicInfo = Field(..., description="用户基础信息字典")
    consumption_data: list[ConsumptionData] = Field(..., description="消费数据 DataFrame 或 记录列表")


class UserInfoPointsStateOutput(BaseModel):
    """用户信息点提取的输出结果。"""

    user_id: str = Field(..., description="用户ID")
    chat_info_points: list[InfoPoint] = Field(..., description="聊天记录结构化信息点列表")
    questionnaire_info_points: list[InfoPoint] = Field(..., description="问卷结构化信息点列表")
    behavior_info_points: list[InfoPoint] = Field(..., description="行为数据结构化信息点列表")
    basic_info_points: list[InfoPoint] = Field(..., description="基础信息结构化信息点列表")
    consumption_info_points: list[InfoPoint] = Field(..., description="消费数据结构化信息点列表")
