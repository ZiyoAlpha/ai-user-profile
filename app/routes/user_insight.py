from fastapi import APIRouter

from app.schema.user_insight import UserInsightAnalysisRequest, UserInsightStateResponse
from app.services.user_insight import analyze_user_insight as analyze_user_insight_service

router = APIRouter(tags=["用户档案"])


@router.post("/api/v1/user-insight", response_model=UserInsightStateResponse)
async def analyze_user_insight(request: UserInsightAnalysisRequest):
    """
    用户画像与机会洞察分析

    基于多源信息点数据，生成用户画像侧写报告、关键事件洞察和机会风险分析。
    """
    return await analyze_user_insight_service(request)
