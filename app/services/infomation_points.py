from loguru import logger

from app.agent.info_points.agent import analyze_user_info_points
from app.schema.infomation_points import ExtractInfoPoints, ExtractInfoPointsRequest
from app.schema.response import error, success


async def extract_info_points(request: ExtractInfoPointsRequest):
    try:
        logger.info(f"开始提取用户 {request.user_id} 的信息点")

        # 打印输入数据规模概览
        logger.info(
            "输入数据概览: 聊天记录({}), 行为数据({}), 问卷({}), 消费数据({})",
            len(request.chat_records) if request.chat_records else 0,
            len(request.behavior_points) if request.behavior_points else 0,
            len(request.questionnaire_data) if request.questionnaire_data else 0,
            len(request.consumption_data) if request.consumption_data else 0,
        )

        # 构造输入数据
        user_data = {
            "user_id": request.user_id,
            "basic_info": request.basic_info.model_dump() if request.basic_info else {},
            "chat_records": [chat.model_dump() for chat in request.chat_records] if request.chat_records else [],
            "behavior_points": [point.model_dump() for point in request.behavior_points]
            if request.behavior_points
            else [],
            "questionnaire_data": [q.model_dump() for q in request.questionnaire_data]
            if request.questionnaire_data
            else [],
            "consumption_data": [c.model_dump() for c in request.consumption_data] if request.consumption_data else [],
        }

        # 调用 LangGraph 工作流
        analysis_result = await analyze_user_info_points(user_data)

        # 构造响应
        response_data = ExtractInfoPoints(**analysis_result)
        # 统计信息点数量
        total_points = (
            len(response_data.basic_info_points)
            + len(response_data.consumption_info_points)
            + len(response_data.chat_info_points)
            + len(response_data.questionnaire_info_points)
            + len(response_data.behavior_info_points)
        )

        logger.info(
            f"用户 {request.user_id} 分析完成 - "
            f"基础({len(response_data.basic_info_points)}) "
            f"消费({len(response_data.consumption_info_points)}) "
            f"聊天({len(response_data.chat_info_points)}) "
            f"问卷({len(response_data.questionnaire_info_points)}) "
            f"行为({len(response_data.behavior_info_points)}) "
            f"共 {total_points} 个信息点"
        )

        return success(data=response_data, message="分析成功")

    except Exception as e:
        logger.exception(f"用户 {request.user_id} 数据分析失败: {e!s}")
        return error(message="数据分析失败")
