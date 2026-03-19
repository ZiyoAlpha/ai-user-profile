from loguru import logger

from app.agent.user_insight.agent import analyze_user_insight as analyze_user_insight_process
from app.schema.response import error, success
from app.schema.user_insight import UserInsightAnalysisRequest, UserInsightState


async def analyze_user_insight(request: UserInsightAnalysisRequest):
    try:
        logger.info("开始分析用户 {} 的画像与机会洞察", request.user_id)
        if not request.info_points:
            logger.warning("用户 {} 没有提供有效信息点，无法进行分析", request.user_id)
            return error(message="没有提供有效信息点，无法进行分析")

        # 打印输入数据概览
        logger.info("输入信息点规模: {} 条", len(request.info_points))

        # 构造输入数据
        user_data = {
            "user_id": request.user_id,
            "info_points": [point.model_dump() for point in request.info_points] if request.info_points else [],
        }

        analysis_result = await analyze_user_insight_process(user_data)

        # 构造响应
        response_data = UserInsightState(**analysis_result)

        logger.info(
            "用户 {} 分析完成 - 画像标签({}) 关键事件({}) 机会风险({})",
            request.user_id,
            len(response_data.panorama_profile.tags) if response_data.panorama_profile else 0,
            len(response_data.journey_review),
            len(response_data.operation_plan.conversion_opportunity),
        )

        return success(data=response_data, message="分析成功")

    except Exception as e:
        logger.exception("用户 {} 画像洞察分析失败: {}", request.user_id, e)
        return error(message="画像洞察分析失败")
