"""
通用Agent模块 - Schema定义

定义通用Agent的状态模型、任务模型、工具定义和输出模型
"""

import operator
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator


class TaskStatus(str, Enum):
    """任务状态枚举"""
    PENDING = "pending"      # 待执行
    RUNNING = "running"      # 执行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"        # 执行失败
    SKIPPED = "skipped"      # 已跳过


class Task(BaseModel):
    """子任务定义"""
    task_id: str = Field(..., description="任务唯一标识")
    name: str = Field(..., description="任务名称")
    description: str = Field(..., description="任务描述")
    tool_name: str | None = Field(None, description="需要调用的工具名称")
    tool_params: dict[str, Any] = Field(default_factory=dict, description="工具参数")
    dependencies: list[str] = Field(default_factory=list, description="依赖的任务ID列表")
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="任务状态")
    result: Any = Field(default=None, description="任务执行结果")
    error_message: str | None = Field(None, description="错误信息")
    retry_count: int = Field(default=0, description="重试次数")
    max_retries: int = Field(default=3, description="最大重试次数")
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"), description="创建时间")
    completed_at: str | None = Field(None, description="完成时间")


class ToolParameter(BaseModel):
    """工具参数定义"""
    name: str = Field(..., description="参数名称")
    type: str = Field(..., description="参数类型")
    description: str = Field(..., description="参数描述")
    required: bool = Field(default=True, description="是否必填")
    default: Any = Field(default=None, description="默认值")


class ToolDefinition(BaseModel):
    """工具定义"""
    name: str = Field(..., description="工具名称")
    description: str = Field(..., description="工具功能描述")
    parameters: list[ToolParameter] = Field(default_factory=list, description="参数列表")
    return_type: str = Field(default="Any", description="返回值类型")


class IntentAnalysis(BaseModel):
    """意图分析结果"""
    original_goal: str = Field(..., description="原始任务目标")
    intent_type: str = Field(..., description="意图类型")
    key_entities: list[str] = Field(default_factory=list, description="关键实体")
    requirements: list[str] = Field(default_factory=list, description="任务要求")
    constraints: list[str] = Field(default_factory=list, description="约束条件")
    estimated_complexity: Literal["low", "medium", "high"] = Field(default="medium", description="预估复杂度")


class ExecutionPlan(BaseModel):
    """执行计划"""
    plan_id: str = Field(..., description="计划ID")
    tasks: list[Task] = Field(default_factory=list, description="任务列表")
    parallel_groups: list[list[str]] = Field(default_factory=list, description="可并行执行的任务组")
    total_steps: int = Field(default=0, description="总步骤数")
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"), description="创建时间")


class ToolExecutionResult(BaseModel):
    """工具执行结果"""
    task_id: str = Field(..., description="任务ID")
    tool_name: str = Field(..., description="工具名称")
    success: bool = Field(..., description="是否成功")
    result: Any = Field(default=None, description="执行结果")
    error_message: str | None = Field(None, description="错误信息")
    execution_time: float = Field(default=0.0, description="执行耗时(秒)")
    cost: float = Field(default=0.0, description="调用成本")


class GeneralAgentState(BaseModel):
    """
    通用Agent工作流状态

    输入字段:
        - task_goal: 任务目标描述
        - context: 任务上下文信息
        - available_tools: 可用工具列表
        - max_iterations: 最大迭代次数

    中间状态字段:
        - intent_analysis: 意图分析结果
        - execution_plan: 执行计划
        - current_task_id: 当前执行的任务ID
        - execution_results: 工具执行结果列表
        - iteration_count: 当前迭代次数

    输出字段:
        - final_result: 最终结果
        - execution_summary: 执行摘要
        - total_cost: 总成本
    """
    # 输入字段
    task_goal: str = Field(..., description="任务目标")
    context: dict[str, Any] = Field(default_factory=dict, description="任务上下文")
    available_tools: list[ToolDefinition] = Field(default_factory=list, description="可用工具列表")
    max_iterations: int = Field(default=10, description="最大迭代次数")

    # 中间状态
    intent_analysis: IntentAnalysis | None = Field(None, description="意图分析结果")
    execution_plan: ExecutionPlan | None = Field(None, description="执行计划")
    current_task_id: str | None = Field(None, description="当前任务ID")
    execution_results: Annotated[list[ToolExecutionResult], operator.add] = Field(
        default_factory=list, description="执行结果列表"
    )
    iteration_count: int = Field(default=0, description="当前迭代次数")

    # 输出字段
    final_result: Any = Field(default=None, description="最终结果")
    execution_summary: dict[str, Any] = Field(default_factory=dict, description="执行摘要")
    total_cost: Annotated[float, operator.add] = Field(default=0.0, description="总成本")


class GeneralAgentInput(BaseModel):
    """通用Agent输入参数"""
    task_goal: str = Field(..., description="任务目标")
    context: dict[str, Any] = Field(default_factory=dict, description="任务上下文")
    tools: list[str] = Field(default_factory=list, description="指定要使用的工具名称列表")
    max_iterations: int = Field(default=10, description="最大迭代次数")


class GeneralAgentOutput(BaseModel):
    """通用Agent输出结果"""
    success: bool = Field(..., description="是否成功")
    result: Any = Field(default=None, description="执行结果")
    execution_summary: dict[str, Any] = Field(default_factory=dict, description="执行摘要")
    tasks_completed: int = Field(default=0, description="完成的任务数")
    tasks_failed: int = Field(default=0, description="失败的任务数")
    total_cost: float = Field(default=0.0, description="总成本")
    execution_time: float = Field(default=0.0, description="执行耗时(秒)")
