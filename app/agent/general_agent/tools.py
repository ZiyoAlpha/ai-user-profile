"""
通用Agent模块 - 工具注册与管理

提供工具注册中心、装饰器模式注册工具、内置常用工具
"""

import asyncio
import json
import time
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from loguru import logger

from app.agent.general_agent.schema import ToolDefinition, ToolExecutionResult, ToolParameter

T = TypeVar("T")


class ToolRegistry:
    """工具注册中心"""

    _instance = None
    _tools: dict[str, Callable] = {}
    _tool_definitions: dict[str, ToolDefinition] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def register(
        self,
        name: str,
        func: Callable,
        description: str,
        parameters: list[ToolParameter] | None = None,
        return_type: str = "Any",
    ) -> None:
        """注册工具"""
        self._tools[name] = func
        self._tool_definitions[name] = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters or [],
            return_type=return_type,
        )
        logger.debug("工具已注册: {}", name)

    def get_tool(self, name: str) -> Callable | None:
        """获取工具函数"""
        return self._tools.get(name)

    def get_tool_definition(self, name: str) -> ToolDefinition | None:
        """获取工具定义"""
        return self._tool_definitions.get(name)

    def list_tools(self) -> list[str]:
        """列出所有已注册的工具名称"""
        return list(self._tools.keys())

    def get_all_definitions(self) -> list[ToolDefinition]:
        """获取所有工具定义"""
        return list(self._tool_definitions.values())

    def has_tool(self, name: str) -> bool:
        """检查工具是否已注册"""
        return name in self._tools

    def _validate_and_convert_params(
        self, tool_name: str, params: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """
        校验并转换参数
        
        返回: (转换后的参数, 错误列表)
        """
        tool_def = self._tool_definitions.get(tool_name)
        if not tool_def:
            return params, [f"工具 '{tool_name}' 未定义"]
        
        errors = []
        converted = {}
        
        # 检查必填参数
        for param in tool_def.parameters:
            param_name = param.name
            
            if param_name not in params or params[param_name] is None:
                if param.required:
                    errors.append(f"缺少必填参数: {param_name}")
                    continue
                else:
                    # 使用默认值
                    converted[param_name] = param.default
                    continue
            
            value = params[param_name]
            
            # 类型转换
            try:
                if param.type == "str" and not isinstance(value, str):
                    converted[param_name] = str(value)
                elif param.type == "int":
                    converted[param_name] = int(value)
                elif param.type == "float":
                    converted[param_name] = float(value)
                elif param.type == "bool":
                    if isinstance(value, str):
                        converted[param_name] = value.lower() in ("true", "1", "yes", "on")
                    else:
                        converted[param_name] = bool(value)
                elif param.type == "dict":
                    if isinstance(value, str):
                        converted[param_name] = json.loads(value)
                    elif isinstance(value, dict):
                        converted[param_name] = value
                    else:
                        errors.append(f"参数 {param_name} 必须是dict类型")
                        continue
                elif param.type == "list":
                    if isinstance(value, str):
                        converted[param_name] = json.loads(value)
                    elif isinstance(value, list):
                        converted[param_name] = value
                    else:
                        errors.append(f"参数 {param_name} 必须是list类型")
                        continue
                else:
                    converted[param_name] = value
            except (ValueError, json.JSONDecodeError) as e:
                errors.append(f"参数 {param_name} 类型转换失败: {e}")
        
        # 检查未知参数
        defined_params = {p.name for p in tool_def.parameters}
        for key in params:
            if key not in defined_params:
                logger.warning("工具 {} 接收到未知参数: {}", tool_name, key)
        
        return converted, errors

    async def execute(
        self, task_id: str, tool_name: str, params: dict[str, Any]
    ) -> ToolExecutionResult:
        """执行工具"""
        start_time = time.time()
        cost = 0.0

        if not self.has_tool(tool_name):
            return ToolExecutionResult(
                task_id=task_id,
                tool_name=tool_name,
                success=False,
                error_message=f"工具 '{tool_name}' 未注册",
                execution_time=time.time() - start_time,
                cost=cost,
            )

        # 参数校验和转换
        converted_params, errors = self._validate_and_convert_params(tool_name, params)
        if errors:
            return ToolExecutionResult(
                task_id=task_id,
                tool_name=tool_name,
                success=False,
                error_message=f"参数校验失败: {'; '.join(errors)}",
                execution_time=time.time() - start_time,
                cost=cost,
            )

        try:
            tool_func = self._tools[tool_name]

            # 检查是否是异步函数
            if asyncio.iscoroutinefunction(tool_func):
                result = await tool_func(**converted_params)
            else:
                result = tool_func(**converted_params)

            execution_time = time.time() - start_time

            return ToolExecutionResult(
                task_id=task_id,
                tool_name=tool_name,
                success=True,
                result=result,
                execution_time=execution_time,
                cost=cost,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            logger.exception("工具执行失败: {}, 任务ID: {}", tool_name, task_id)
            return ToolExecutionResult(
                task_id=task_id,
                tool_name=tool_name,
                success=False,
                error_message=str(e),
                execution_time=execution_time,
                cost=cost,
            )


# 全局工具注册中心实例
tool_registry = ToolRegistry()


def tool(
    name: str | None = None,
    description: str = "",
    parameters: list[ToolParameter] | None = None,
    return_type: str = "Any",
):
    """
    工具装饰器

    用法:
        @tool(name="my_tool", description="工具描述")
        async def my_tool_func(param1: str, param2: int) -> dict:
            return {"result": "success"}
    """

    def decorator(func: Callable) -> Callable:
        tool_name = name or func.__name__
        tool_registry.register(
            name=tool_name,
            func=func,
            description=description or func.__doc__ or "",
            parameters=parameters,
            return_type=return_type,
        )
        return func

    return decorator


# ==================== 内置工具 ====================


@tool(
    name="http_request",
    description="发送HTTP请求",
    parameters=[
        ToolParameter(name="url", type="str", description="请求URL", required=True),
        ToolParameter(name="method", type="str", description="请求方法(GET/POST/PUT/DELETE)", required=False, default="GET"),
        ToolParameter(name="headers", type="dict", description="请求头", required=False, default={}),
        ToolParameter(name="params", type="dict", description="URL参数", required=False, default={}),
        ToolParameter(name="data", type="dict", description="请求体数据", required=False, default=None),
        ToolParameter(name="timeout", type="int", description="超时时间(秒)", required=False, default=30),
    ],
    return_type="dict",
)
async def http_request_tool(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    params: dict | None = None,
    data: dict | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """发送HTTP请求并返回响应"""
    headers = headers or {}
    params = params or {}

    async with httpx.AsyncClient(timeout=timeout) as client:
        if method.upper() == "GET":
            response = await client.get(url, headers=headers, params=params)
        elif method.upper() == "POST":
            response = await client.post(url, headers=headers, json=data)
        elif method.upper() == "PUT":
            response = await client.put(url, headers=headers, json=data)
        elif method.upper() == "DELETE":
            response = await client.delete(url, headers=headers, params=params)
        else:
            raise ValueError(f"不支持的HTTP方法: {method}")

        response.raise_for_status()

        # 尝试解析JSON响应
        try:
            content = response.json()
        except json.JSONDecodeError:
            content = {"text": response.text}

        return {
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "content": content,
        }


@tool(
    name="data_transform",
    description="数据转换工具，支持JSON解析、格式转换等",
    parameters=[
        ToolParameter(name="data", type="Any", description="输入数据", required=True),
        ToolParameter(name="operation", type="str", description="操作类型(parse_json/to_json/extract/filter)", required=True),
        ToolParameter(name="path", type="str", description="提取路径(用于extract操作)", required=False, default=None),
        ToolParameter(name="condition", type="str", description="过滤条件(用于filter操作)", required=False, default=None),
    ],
    return_type="Any",
)
def data_transform_tool(
    data: Any,
    operation: str,
    path: str | None = None,
    condition: str | None = None,
) -> Any:
    """数据转换工具"""
    if operation == "parse_json":
        if isinstance(data, str):
            return json.loads(data)
        return data

    elif operation == "to_json":
        return json.dumps(data, ensure_ascii=False, default=str)

    elif operation == "extract":
        if not path:
            raise ValueError("extract操作需要提供path参数")
        keys = path.split(".")
        result = data
        for key in keys:
            if isinstance(result, dict):
                result = result.get(key)
            elif isinstance(result, list) and key.isdigit():
                result = result[int(key)]
            else:
                return None
        return result

    elif operation == "filter":
        if not isinstance(data, list):
            raise ValueError("filter操作需要列表类型数据")
        if not condition:
            return data
        # 简单的条件过滤实现
        # 格式: "key=value" 或 "key!=value"
        if "!=" in condition:
            key, value = condition.split("!=", 1)
            key, value = key.strip(), value.strip()
            return [item for item in data if isinstance(item, dict) and str(item.get(key)) != value]
        elif "=" in condition:
            key, value = condition.split("=", 1)
            key, value = key.strip(), value.strip()
            return [item for item in data if isinstance(item, dict) and str(item.get(key)) == value]
        return data

    else:
        raise ValueError(f"不支持的操作类型: {operation}")


@tool(
    name="text_process",
    description="文本处理工具，支持拼接、分割、替换等操作",
    parameters=[
        ToolParameter(name="text", type="str", description="输入文本", required=True),
        ToolParameter(name="operation", type="str", description="操作类型(join/split/replace/truncate)", required=True),
        ToolParameter(name="args", type="list", description="操作参数", required=False, default=[]),
    ],
    return_type="str",
)
def text_process_tool(
    text: str | list,
    operation: str,
    args: list | None = None,
) -> str:
    """文本处理工具"""
    args = args or []

    if operation == "join":
        if isinstance(text, list):
            separator = args[0] if args else ""
            return separator.join(str(item) for item in text)
        return str(text)

    elif operation == "split":
        separator = args[0] if args else " "
        return text.split(separator) if isinstance(text, str) else [text]

    elif operation == "replace":
        if len(args) < 2:
            raise ValueError("replace操作需要提供old和new两个参数")
        old, new = args[0], args[1]
        return text.replace(old, new) if isinstance(text, str) else text

    elif operation == "truncate":
        max_length = int(args[0]) if args else 100
        suffix = args[1] if len(args) > 1 else "..."
        if isinstance(text, str) and len(text) > max_length:
            return text[:max_length] + suffix
        return text

    else:
        raise ValueError(f"不支持的操作类型: {operation}")


@tool(
    name="wait",
    description="等待指定时间",
    parameters=[
        ToolParameter(name="seconds", type="float", description="等待秒数", required=True),
    ],
    return_type="dict",
)
async def wait_tool(seconds: float) -> dict[str, Any]:
    """异步等待工具"""
    await asyncio.sleep(seconds)
    return {"waited_seconds": seconds, "status": "completed"}


def register_project_tools() -> None:
    """注册项目内部的其他Agent模块作为工具"""
    # 这里可以注册项目中已有的Agent模块
    # 例如: info_points, user_insight, detection 等

    @tool(
        name="analyze_info_points",
        description="分析用户信息点(调用info_points模块)",
        parameters=[
            ToolParameter(name="user_id", type="str", description="用户ID", required=True),
            ToolParameter(name="chat_records", type="list", description="聊天记录", required=False, default=[]),
            ToolParameter(name="questionnaire_data", type="list", description="问卷数据", required=False, default=[]),
            ToolParameter(name="behavior_points", type="list", description="行为数据", required=False, default=[]),
            ToolParameter(name="basic_info", type="dict", description="基础信息", required=False, default={}),
            ToolParameter(name="consumption_data", type="list", description="消费数据", required=False, default=[]),
        ],
        return_type="dict",
    )
    async def analyze_info_points_tool(
        user_id: str,
        chat_records: list | None = None,
        questionnaire_data: list | None = None,
        behavior_points: list | None = None,
        basic_info: dict | None = None,
        consumption_data: list | None = None,
    ) -> dict[str, Any]:
        """调用info_points模块分析用户信息点"""
        # 延迟导入避免循环依赖
        from app.agent.info_points.agent import analyze_user_info_points

        state = {
            "user_id": user_id,
            "chat_records": chat_records or [],
            "questionnaire_data": questionnaire_data or [],
            "behavior_points": behavior_points or [],
            "basic_info": basic_info or {},
            "consumption_data": consumption_data or [],
        }

        result = await analyze_user_info_points(state)
        return result

    @tool(
        name="generate_user_insight",
        description="生成用户洞察(调用user_insight模块)",
        parameters=[
            ToolParameter(name="user_id", type="str", description="用户ID", required=True),
            ToolParameter(name="info_points", type="list", description="信息点列表", required=True),
        ],
        return_type="dict",
    )
    async def generate_user_insight_tool(
        user_id: str,
        info_points: list,
    ) -> dict[str, Any]:
        """调用user_insight模块生成用户洞察"""
        # 延迟导入避免循环依赖
        from app.agent.user_insight.agent import analyze_user_insight

        state = {
            "user_id": user_id,
            "info_points": info_points,
        }

        result = await analyze_user_insight(state)
        return result

    @tool(
        name="detect_consistency",
        description="检测档案一致性(调用detection模块)",
        parameters=[
            ToolParameter(name="user_id", type="str", description="用户ID", required=True),
            ToolParameter(name="original_data", type="dict", description="原始数据", required=True),
            ToolParameter(name="generated_profile", type="dict", description="生成的档案", required=True),
        ],
        return_type="dict",
    )
    async def detect_consistency_tool(
        user_id: str,
        original_data: dict,
        generated_profile: dict,
    ) -> dict[str, Any]:
        """调用detection模块检测档案一致性"""
        # 延迟导入避免循环依赖
        from app.agent.detection.agent import consistency_detection_graph
        from app.agent.detection.schema import ConsistencyDetectionState

        state = ConsistencyDetectionState(
            user_id=user_id,
            original_data=original_data,
            generated_profile=generated_profile,
        )

        result = await consistency_detection_graph.ainvoke(state)
        return result

    logger.info("项目工具注册完成")


# 初始化时注册项目工具
register_project_tools()
