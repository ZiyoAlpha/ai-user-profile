"""
通用Agent模块 - LangGraph工作流

实现意图拆解、任务规划、工具调用、结果整合的完整工作流
"""

import asyncio
import time
import uuid
from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph
from loguru import logger
from pydantic import BaseModel

from app.agent.general_agent.prompt import (
    get_intent_analysis_prompt,
    get_result_integration_prompt,
    get_task_planning_prompt,
)
from app.agent.general_agent.schema import (
    ExecutionPlan,
    GeneralAgentInput,
    GeneralAgentOutput,
    GeneralAgentState,
    IntentAnalysis,
    Task,
    TaskStatus,
    ToolDefinition,
    ToolExecutionResult,
)
from app.agent.general_agent.tools import tool_registry
from app.agent.info_points.util import async_timer
from app.llm.llm_client import qwen_llm_client

model_name = "qwen-plus"


class IntentAnalysisResponse(BaseModel):
    """意图分析响应模型"""
    original_goal: str
    intent_type: str
    key_entities: list[str]
    requirements: list[str]
    constraints: list[str]
    estimated_complexity: str


class TaskPlanningResponse(BaseModel):
    """任务规划响应模型"""
    plan_id: str
    tasks: list[dict]
    parallel_groups: list[list[str]]
    total_steps: int


class ResultIntegrationResponse(BaseModel):
    """结果整合响应模型"""
    success: bool
    result: dict[str, Any]
    execution_summary: dict[str, Any]


@async_timer("意图分析")
async def node_analyze_intent(state: GeneralAgentState) -> dict[str, Any]:
    """意图分析节点 - 分析任务目标，提取关键信息"""
    logger.info("开始意图分析，任务目标: {}", state.task_goal[:100])

    try:
        prompt = get_intent_analysis_prompt(
            task_goal=state.task_goal,
            context=state.context,
        )

        response, cost = await qwen_llm_client.call_structured(
            system_message=get_system_prompt(),
            user_message=prompt,
            response_model=IntentAnalysisResponse,
            model_name=model_name,
            max_tokens=4096,
        )

        intent_analysis = IntentAnalysis(
            original_goal=response.original_goal,
            intent_type=response.intent_type,
            key_entities=response.key_entities,
            requirements=response.requirements,
            constraints=response.constraints,
            estimated_complexity=response.estimated_complexity,
        )

        logger.info(
            "意图分析完成，类型: {}, 复杂度: {}",
            intent_analysis.intent_type,
            intent_analysis.estimated_complexity,
        )

        return {
            "intent_analysis": intent_analysis,
            "total_cost": cost,
        }
    except Exception as e:
        logger.exception("意图分析失败: {}", e)
        raise


@async_timer("任务规划")
async def node_plan_tasks(state: GeneralAgentState) -> dict[str, Any]:
    """任务规划节点 - 制定执行计划"""
    if not state.intent_analysis:
        logger.warning("意图分析结果为空，跳过任务规划")
        return {"execution_plan": None}

    logger.info("开始任务规划")

    # 获取可用工具
    available_tools = state.available_tools
    if not available_tools:
        available_tools = tool_registry.get_all_definitions()

    try:
        prompt = get_task_planning_prompt(
            intent_analysis=state.intent_analysis.model_dump(),
            available_tools=available_tools,
            context=state.context,
        )

        response, cost = await qwen_llm_client.call_structured(
            system_message=get_system_prompt(),
            user_message=prompt,
            response_model=TaskPlanningResponse,
            model_name=model_name,
            max_tokens=4096,
        )

        # 构建任务列表
        tasks = []
        for task_data in response.tasks:
            task = Task(
                task_id=task_data.get("task_id", f"task_{uuid.uuid4().hex[:8]}"),
                name=task_data.get("name", "未命名任务"),
                description=task_data.get("description", ""),
                tool_name=task_data.get("tool_name"),
                tool_params=task_data.get("tool_params", {}),
                dependencies=task_data.get("dependencies", []),
                status=TaskStatus(task_data.get("status", "pending")),
                max_retries=task_data.get("max_retries", 3),
            )
            tasks.append(task)

        execution_plan = ExecutionPlan(
            plan_id=response.plan_id,
            tasks=tasks,
            parallel_groups=response.parallel_groups,
            total_steps=response.total_steps,
        )

        logger.info(
            "任务规划完成，共 {} 个任务，{} 个并行组",
            len(tasks),
            len(response.parallel_groups),
        )

        return {
            "execution_plan": execution_plan,
            "total_cost": cost,
        }
    except Exception as e:
        logger.exception("任务规划失败: {}", e)
        raise


def resolve_tool_params(task: Task, completed_tasks: dict[str, Task]) -> dict:
    """解析工具参数，支持引用前置任务结果
    
    支持以下占位符:
    - {{task_id.result}} - 引用指定任务的结果
    - {{task_id.result.key}} - 引用指定任务结果的某个字段
    """
    import re
    
    params = task.tool_params.copy()
    
    def resolve_value(value):
        if isinstance(value, str):
            # 匹配 {{task_id.result}} 或 {{task_id.result.key}}
            pattern = r'\{\{(\w+)\.result(\.\w+)?\}\}'
            matches = re.findall(pattern, value)
            
            for task_id, key_path in matches:
                if task_id in completed_tasks:
                    result = completed_tasks[task_id].result
                    if key_path:
                        # 提取嵌套字段，如 .key.subkey
                        keys = key_path[1:].split('.')  # 去掉开头的.
                        for key in keys:
                            if isinstance(result, dict) and key in result:
                                result = result[key]
                            else:
                                result = None
                                break
                    
                    # 替换占位符
                    placeholder = f'{{{{{task_id}.result{key_path or ""}}}}}'
                    if isinstance(result, (dict, list)):
                        # 如果结果是复杂类型，直接返回（仅支持完整替换）
                        if value == placeholder:
                            return result
                    else:
                        value = value.replace(placeholder, str(result) if result is not None else '')
            
            return value
        elif isinstance(value, dict):
            return {k: resolve_value(v) for k, v in value.items()}
        elif isinstance(value, list):
            return [resolve_value(item) for item in value]
        return value
    
    return {k: resolve_value(v) for k, v in params.items()}


async def execute_single_task(task: Task, completed_tasks: dict[str, Task] | None = None) -> ToolExecutionResult:
    """执行单个任务"""
    logger.debug("执行任务: {} ({})", task.name, task.task_id)

    if not task.tool_name:
        # 无工具任务，直接标记完成
        return ToolExecutionResult(
            task_id=task.task_id,
            tool_name="none",
            success=True,
            result={"message": "无需工具执行的任务"},
        )

    # 解析工具参数（支持引用前置任务结果）
    resolved_params = resolve_tool_params(task, completed_tasks or {})
    logger.debug("任务 {} 解析后的参数: {}", task.task_id, resolved_params)

    # 执行工具调用
    result = await tool_registry.execute(
        task_id=task.task_id,
        tool_name=task.tool_name,
        params=resolved_params,
    )

    return result


async def execute_task_group(tasks: list[Task], completed_tasks: dict[str, Task] | None = None) -> list[ToolExecutionResult]:
    """并行执行任务组"""
    if not tasks:
        return []

    completed = completed_tasks or {}
    
    # 使用TaskGroup并行执行
    async with asyncio.TaskGroup() as tg:
        task_coros = [execute_single_task(task, completed) for task in tasks]
        async_tasks = [tg.create_task(coro) for coro in task_coros]

    results = [task.result() for task in async_tasks]
    return results


@async_timer("工具执行")
async def node_execute_tools(state: GeneralAgentState) -> dict[str, Any]:
    """工具执行节点 - 执行计划中的任务"""
    if not state.execution_plan:
        logger.warning("执行计划为空，跳过工具执行")
        return {"execution_results": []}

    execution_plan = state.execution_plan
    all_results: list[ToolExecutionResult] = []
    total_cost = 0.0

    logger.info("开始执行工具，共 {} 个任务", len(execution_plan.tasks))

    # 构建任务ID到任务的映射
    task_map = {task.task_id: task for task in execution_plan.tasks}
    completed_tasks: set[str] = set()
    failed_tasks: set[str] = set()

    # 按依赖关系执行任务
    remaining_tasks = set(task_map.keys())

    while remaining_tasks:
        # 找出当前可执行的任务(依赖已完成)
        executable_tasks = []
        for task_id in remaining_tasks:
            task = task_map[task_id]
            deps_satisfied = all(
                dep in completed_tasks for dep in task.dependencies
            )
            if deps_satisfied:
                executable_tasks.append(task)

        if not executable_tasks:
            # 存在循环依赖或无法执行的任务
            logger.error("存在无法执行的任务，可能原因: 循环依赖或依赖任务失败")
            break

        # 并行执行当前可执行的任务
        logger.debug("当前可执行任务: {}", [t.task_id for t in executable_tasks])
        results = await execute_task_group(executable_tasks, task_map)

        # 处理结果
        for task, result in zip(executable_tasks, results):
            all_results.append(result)
            remaining_tasks.discard(task.task_id)

            if result.success:
                completed_tasks.add(task.task_id)
                task.status = TaskStatus.COMPLETED
                task.result = result.result
                logger.debug("任务完成: {}", task.task_id)
            else:
                failed_tasks.add(task.task_id)
                task.status = TaskStatus.FAILED
                task.error_message = result.error_message
                logger.warning("任务失败: {}, 错误: {}", task.task_id, result.error_message)

                # 检查是否需要重试
                if task.retry_count < task.max_retries:
                    task.retry_count += 1
                    task.status = TaskStatus.PENDING
                    remaining_tasks.add(task.task_id)
                    failed_tasks.discard(task.task_id)
                    logger.info("任务 {} 将重试 (第{}次)", task.task_id, task.retry_count)

    logger.info(
        "工具执行完成，成功: {}，失败: {}",
        len(completed_tasks),
        len(failed_tasks),
    )

    return {
        "execution_results": all_results,
        "total_cost": total_cost,
    }


@async_timer("结果整合")
async def node_integrate_results(state: GeneralAgentState) -> dict[str, Any]:
    """结果整合节点 - 汇总执行结果"""
    if not state.execution_results:
        logger.warning("执行结果为空，返回默认结果")
        return {
            "final_result": {"message": "无执行结果"},
            "execution_summary": {
                "total_tasks": 0,
                "completed_tasks": 0,
                "failed_tasks": 0,
                "execution_status": "no_execution",
            },
        }

    logger.info("开始结果整合")

    # 统计执行结果
    total_tasks = len(state.execution_results)
    completed_tasks = sum(1 for r in state.execution_results if r.success)
    failed_tasks = total_tasks - completed_tasks

    execution_status = "success"
    if failed_tasks > 0:
        execution_status = "partial_success" if completed_tasks > 0 else "failed"

    try:
        prompt = get_result_integration_prompt(
            task_goal=state.task_goal,
            execution_results=[r.model_dump() for r in state.execution_results],
            execution_plan=state.execution_plan.model_dump() if state.execution_plan else {},
        )

        response, cost = await qwen_llm_client.call_structured(
            system_message=get_system_prompt(),
            user_message=prompt,
            response_model=ResultIntegrationResponse,
            model_name=model_name,
            max_tokens=4096,
        )

        execution_summary = {
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "failed_tasks": failed_tasks,
            "execution_status": execution_status,
        }

        logger.info("结果整合完成，执行状态: {}", execution_status)

        return {
            "final_result": response.result,
            "execution_summary": execution_summary,
            "total_cost": cost,
        }
    except Exception as e:
        logger.exception("结果整合失败: {}", e)
        # 返回基本结果
        return {
            "final_result": {
                "execution_results": [r.model_dump() for r in state.execution_results],
            },
            "execution_summary": {
                "total_tasks": total_tasks,
                "completed_tasks": completed_tasks,
                "failed_tasks": failed_tasks,
                "execution_status": execution_status,
            },
        }


def get_system_prompt() -> str:
    """获取系统提示词"""
    from app.agent.general_agent.prompt import get_system_prompt as _get_system_prompt
    return _get_system_prompt()


def get_general_agent_graph():
    """构建通用Agent的LangGraph工作流"""

    graph = StateGraph(GeneralAgentState)

    # 添加节点
    graph.add_node("analyze_intent", node_analyze_intent)
    graph.add_node("plan_tasks", node_plan_tasks)
    graph.add_node("execute_tools", node_execute_tools)
    graph.add_node("integrate_results", node_integrate_results)

    # 添加边
    graph.add_edge(START, "analyze_intent")
    graph.add_edge("analyze_intent", "plan_tasks")
    graph.add_edge("plan_tasks", "execute_tools")
    graph.add_edge("execute_tools", "integrate_results")
    graph.add_edge("integrate_results", END)

    return graph.compile()


general_agent_graph = get_general_agent_graph()


async def execute_general_task(input_data: dict) -> GeneralAgentOutput:
    """
    执行通用任务

    Args:
        input_data: 包含task_goal, context, tools等字段的字典

    Returns:
        GeneralAgentOutput: 执行结果
    """
    start_time = time.time()

    # 构建输入
    general_input = GeneralAgentInput(**input_data)

    # 获取可用工具
    available_tools = []
    if general_input.tools:
        for tool_name in general_input.tools:
            tool_def = tool_registry.get_tool_definition(tool_name)
            if tool_def:
                available_tools.append(tool_def)
    else:
        available_tools = tool_registry.get_all_definitions()

    # 构建初始状态
    initial_state = GeneralAgentState(
        task_goal=general_input.task_goal,
        context=general_input.context,
        available_tools=available_tools,
        max_iterations=general_input.max_iterations,
    )

    logger.info("开始执行通用任务: {}", general_input.task_goal[:100])

    try:
        # 执行工作流
        response = await general_agent_graph.ainvoke(initial_state)

        execution_time = time.time() - start_time

        # 统计任务执行情况
        execution_summary = response.get("execution_summary", {})
        tasks_completed = execution_summary.get("completed_tasks", 0)
        tasks_failed = execution_summary.get("failed_tasks", 0)

        output = GeneralAgentOutput(
            success=execution_summary.get("execution_status") in ["success", "partial_success"],
            result=response.get("final_result"),
            execution_summary=execution_summary,
            tasks_completed=tasks_completed,
            tasks_failed=tasks_failed,
            total_cost=response.get("total_cost", 0.0),
            execution_time=execution_time,
        )

        logger.info(
            "通用任务执行完成，耗时: {:.2f}秒，成本: {:.4f}元，成功: {}/{}",
            execution_time,
            output.total_cost,
            tasks_completed,
            tasks_completed + tasks_failed,
        )

        return output

    except Exception as e:
        logger.exception("通用任务执行失败: {}", e)
        return GeneralAgentOutput(
            success=False,
            result={"error": str(e)},
            execution_summary={"error": str(e)},
            execution_time=time.time() - start_time,
        )


if __name__ == "__main__":
    # 测试示例
    async def test():
        result = await execute_general_task({
            "task_goal": "获取当前时间并格式化输出",
            "context": {"format": "%Y-%m-%d %H:%M:%S"},
        })
        print(result.model_dump_json(indent=2))

    asyncio.run(test())
