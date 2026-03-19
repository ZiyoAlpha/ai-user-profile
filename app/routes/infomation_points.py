from fastapi import APIRouter

from app.schema.infomation_points import ExtractInfoPointsRequest, ExtractInfoPointsResponse
from app.services.infomation_points import extract_info_points as extract_info_points_service

router = APIRouter(tags=["用户信息点"])


@router.post("/api/v1/info-points", response_model=ExtractInfoPointsResponse)
async def extract_info_points(request: ExtractInfoPointsRequest):
    """
    对用户的基础信息、聊天记录、行为数据、问卷数据、消费数据进行综合分析，
    提取结构化的信息点。

    """
    return await extract_info_points_service(request)
