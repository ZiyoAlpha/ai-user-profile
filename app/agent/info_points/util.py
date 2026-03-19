import json
import time
from asyncio import Semaphore, TaskGroup
from collections.abc import Callable
from functools import wraps
from typing import Any

from loguru import logger

from app.agent.constant import MAX_CONCURRENT_TASKS
from app.llm.llm_client import doubao_llm_client, qwen_llm_client


def async_timer(description: str):
    """异步函数计时装饰器"""

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            start_time = time.time()
            try:
                return await func(*args, **kwargs)
            finally:
                elapsed = time.time() - start_time
                logger.info("{} 执行时间: {:.4f}秒", description, elapsed)

        return wrapper

    return decorator


def slice_records_to_json(
    records: list[Any], max_chars: int = 10000, context_overlap: int = 2, serializer: Callable[[Any], str] | None = None
) -> list[str]:
    """切片函数，直接返回序列化后的 JSON 数组字符串。

    Args:
        records: 记录列表
        max_chars: 每个切片 JSON 字符串的最大字符数
        context_overlap: 重叠的记录数量
        serializer: 自定义序列化函数（针对单个元素）

    Returns:
        切片后的 JSON 字符串列表，例如: ['[{...}, {...}]', '[{...}, {...}]']
    """
    if not records:
        return []

    # 默认序列化器（序列化单个元素）
    if serializer is None:

        def serializer(obj):
            if hasattr(obj, "model_dump"):
                return json.dumps(obj.model_dump(), ensure_ascii=False)
            elif hasattr(obj, "__dict__"):
                return json.dumps(obj.__dict__, ensure_ascii=False)
            else:
                return json.dumps(obj, ensure_ascii=False, default=str)

    # 一次性序列化所有记录（只序列化一次）
    serialized_items = []
    for record in records:
        try:
            if isinstance(record, str):
                serialized_items.append(record)
            else:
                serialized_items.append(serializer(record))
        except Exception as e:
            logger.warning("序列化失败: {}", e)
            serialized_items.append(json.dumps(str(record)))

    # 预计算每个序列化项的长度
    item_lengths = [len(s) for s in serialized_items]

    # 计算切片 JSON 数组的总长度
    def get_json_array_length(start: int, end: int) -> int:
        """计算 JSON 数组字符串的长度: '[item1, item2, ...]'"""
        if start >= end:
            return 2  # "[]"
        items_length = sum(item_lengths[start:end])
        separators = (end - start - 1) * 2  # ", " (逗号+空格)
        return items_length + separators + 2  # [ 和 ]

    # 快速检查是否需要切片
    total_length = get_json_array_length(0, len(serialized_items))
    if total_length <= max_chars:
        # 直接返回完整的 JSON 数组字符串
        json_str = "[" + ", ".join(serialized_items) + "]"
        return [json_str]

    slices = []
    current_start = 0
    i = 0

    while i < len(serialized_items):
        current_end = i + 1
        slice_length = get_json_array_length(current_start, current_end)

        # 如果加入当前记录后超过阈值
        if slice_length > max_chars and current_end - current_start > 1:
            # 保存当前切片（不包含当前记录）
            slice_items = serialized_items[current_start:i]
            json_str = "[" + ", ".join(slice_items) + "]"
            slices.append(json_str)

            actual_length = len(json_str)
            logger.debug("切片 {}: {} 条记录, {} 字符", len(slices), len(slice_items), actual_length)

            # 使用上下文重叠
            overlap_start = max(current_start, i - context_overlap)
            if overlap_start > current_start:
                current_start = overlap_start
            else:
                # 当单个元素太大时，直接从当前位置开始新切片
                current_start = i
        else:
            i += 1

    # 添加最后一个切片
    if current_start < len(serialized_items):
        slice_items = serialized_items[current_start:]
        json_str = "[" + ", ".join(slice_items) + "]"
        slices.append(json_str)

        actual_length = len(json_str)
        logger.debug("切片 {}: {} 条记录, {} 字符", len(slices), len(slice_items), actual_length)

    logger.debug("切片完成，共 {} 个切片", len(slices))
    return slices


# 信号量控制异步调用
async def semaphore_process_with_llm(
    semaphore: Semaphore,
    prompt: str,
    slice_index: int,
    response_model: type,
    model_name: str = "qwen-plus",
    result_converter: Callable | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """单个切片数据处理函数"""
    async with semaphore:
        logger.debug("开始处理切片 {} (模型: {})", slice_index, model_name)
        try:
            if model_name and model_name.startswith("qwen"):
                llm_client = qwen_llm_client
            else:
                llm_client = doubao_llm_client

            response, cost = await llm_client.call_structured(
                prompt,
                "",
                response_model,
                model_name=model_name,
                max_tokens=8192,
            )
            # 结果转换
            if result_converter:
                result = result_converter(response)
            else:
                result = response

            return result, cost
        except Exception as e:
            logger.exception("切片 {} 处理失败: {}", slice_index, e)
            # raise e
            # 失败时返回空列表, 丢弃当前切片数据，保证整体信息点顺利生成
            return [], 0.0


# 异步并发调用
async def process_slices_concurrently(
    slices: list[str],
    prompt_func: callable,
    response_model: type,
    model_name: str = "qwen-plus",
    result_converter: Callable | None = None,
) -> tuple[list, float]:
    """并发处理数据切片"""
    semaphore = Semaphore(MAX_CONCURRENT_TASKS)
    try:
        async with TaskGroup() as tg:
            tasks = [
                tg.create_task(
                    semaphore_process_with_llm(
                        semaphore=semaphore,
                        prompt=prompt_func(data),
                        slice_index=i + 1,
                        response_model=response_model,
                        model_name=model_name,
                        result_converter=result_converter,
                    )
                )
                for i, data in enumerate(slices)
            ]

        # 并行执行所有切片处理
        all_results = [task.result() for task in tasks]

        # 合并所有结果
        merged_info_points = []
        total_cost = 0.0
        for result, cost in all_results:
            if result:
                merged_info_points.extend(result)
            total_cost += cost

        return merged_info_points, total_cost
    except* Exception as eg:  # 注意：使用 except*
        logger.exception("数据提取信息点失败: {}", eg.exceptions)
        # 抛出第一个异常，而不是整个 ExceptionGroup
        raise RuntimeError("数据提取信息点失败") from eg
