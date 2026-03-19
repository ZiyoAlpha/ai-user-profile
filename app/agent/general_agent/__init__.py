"""
通用Agent模块

提供意图拆解、任务规划、工具调用、结果整合的通用Agent能力

使用示例:
    ```python
    from app.agent.general_agent import execute_general_task, tool, tool_registry

    # 方式1: 使用通用Agent执行任务
    result = await execute_general_task({
        "task_goal": "分析用户画像并生成洞察",
        "context": {"user_id": "12345"},
        "tools": ["analyze_info_points", "generate_user_insight"]
    })

    # 方式2: 注册自定义工具
    @tool(name="my_tool", description="我的自定义工具")
    async def my_tool_func(param: str) -> dict:
        return {"result": param}

    # 方式3: 直接使用工具注册中心
    result = await tool_registry.execute("task_id", "my_tool", {"param": "value"})
    ```
"""

from app.agent.general_agent.agent import (
    execute_general_task,
    general_agent_graph,
    get_general_agent_graph,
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
    ToolParameter,
)
from app.agent.general_agent.tools import tool, tool_registry

__all__ = [
    # Agent核心
    "execute_general_task",
    "general_agent_graph",
    "get_general_agent_graph",
    # Schema模型
    "GeneralAgentState",
    "GeneralAgentInput",
    "GeneralAgentOutput",
    "IntentAnalysis",
    "ExecutionPlan",
    "Task",
    "TaskStatus",
    "ToolDefinition",
    "ToolParameter",
    "ToolExecutionResult",
    # 工具注册
    "tool",
    "tool_registry",
]
