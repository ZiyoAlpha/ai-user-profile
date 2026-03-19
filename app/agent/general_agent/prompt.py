"""
通用Agent模块 - 提示词模板

提供意图分析、任务规划、工具选择等提示词
"""

import json

from app.agent.general_agent.schema import ToolDefinition


def get_intent_analysis_prompt(task_goal: str, context: dict) -> str:
    """
    意图分析提示词

    分析用户的任务目标，提取关键信息
    """
    context_str = json.dumps(context, ensure_ascii=False, indent=2) if context else "{}"

    prompt = f"""你是一个专业的任务意图分析助手。请仔细分析用户的任务目标，提取关键信息。

## 任务目标
{task_goal}

## 上下文信息
```json
{context_str}
```

## 分析要求
请从以下维度分析任务：
1. **意图类型**: 识别任务的主要类型(如:数据分析、内容生成、信息查询、流程执行等)
2. **关键实体**: 提取任务中涉及的关键实体(如:用户ID、时间范围、数据类型等)
3. **任务要求**: 明确任务需要完成的具体内容
4. **约束条件**: 识别任务中的限制条件(如:时间限制、数据范围、格式要求等)
5. **复杂度评估**: 评估任务复杂度(low/medium/high)

## 输出格式
请以JSON格式输出分析结果：
{{
    "original_goal": "原始任务目标",
    "intent_type": "意图类型",
    "key_entities": ["实体1", "实体2"],
    "requirements": ["要求1", "要求2"],
    "constraints": ["约束1", "约束2"],
    "estimated_complexity": "medium"
}}

请确保输出是有效的JSON格式。"""

    return prompt


def get_task_planning_prompt(
    intent_analysis: dict,
    available_tools: list[ToolDefinition],
    context: dict,
) -> str:
    """
    任务规划提示词

    基于意图分析结果，制定详细的执行计划
    """
    def format_param(p):
        req = "必填" if p.required else f"可选,默认:{p.default}"
        return f"    - {p.name}({p.type})[{req}]: {p.description}"
    
    tools_str = "\n\n".join([
        f"工具: {tool.name}\n描述: {tool.description}\n参数:\n" + 
        "\n".join([format_param(p) for p in tool.parameters]) + 
        f"\n返回类型: {tool.return_type}"
        for tool in available_tools
    ]) if available_tools else "无可用工具"

    intent_str = json.dumps(intent_analysis, ensure_ascii=False, indent=2)
    context_str = json.dumps(context, ensure_ascii=False, indent=2) if context else "{}"

    prompt = f"""你是一个专业的任务规划助手。请基于意图分析结果，制定详细的任务执行计划。

## 意图分析结果
```json
{intent_str}
```

## 可用工具
{tools_str}

## 上下文信息
```json
{context_str}
```

## 规划要求
1. **任务拆解**: 将复杂任务拆解为可执行的子任务
2. **依赖关系**: 明确任务之间的依赖关系(哪些任务需要在其他任务完成后执行)
3. **工具选择**: 为每个子任务选择合适的工具
4. **参数映射**: 从上下文中提取工具所需的参数

## 参数格式规范
生成tool_params时，必须遵循以下规则：
- **类型匹配**: 参数值必须符合工具定义的参数类型
- **必填检查**: 所有required=true的参数必须提供值
- **默认值**: required=false的参数如不提供，使用默认值
- **嵌套对象**: dict类型的参数必须是有效的JSON对象
- **数组类型**: list类型的参数必须是JSON数组

参数类型对应示例：
- str: "字符串值"
- int: 123
- float: 3.14
- bool: true/false
- dict: {{"key": "value"}}
- list: ["item1", "item2"]

## 任务状态说明
- pending: 待执行
- running: 执行中
- completed: 已完成
- failed: 执行失败

## 输出格式
请以JSON格式输出执行计划：
{{
    "plan_id": "plan_{{timestamp}}",
    "tasks": [
        {{
            "task_id": "task_1",
            "name": "任务名称",
            "description": "任务详细描述",
            "tool_name": "使用的工具名称(如无工具则null)",
            "tool_params": {{"参数名": "参数值"}},
            "dependencies": [],
            "status": "pending",
            "max_retries": 3
        }}
    ],
    "parallel_groups": [["可并行的任务ID列表"]],
    "total_steps": 3
}}

规划原则：
1. 独立的任务可以并行执行
2. 有依赖关系的任务按顺序执行
3. 每个任务应该有明确的成功标准
4. 考虑错误处理和重试机制

请确保输出是有效的JSON格式。"""

    return prompt


def get_tool_selection_prompt(
    task_description: str,
    available_tools: list[ToolDefinition],
    context: dict,
) -> str:
    """
    工具选择提示词

    为特定任务选择最合适的工具
    """
    tools_str = "\n\n".join([
        f"工具名称: {tool.name}\n描述: {tool.description}\n参数:\n" +
        "\n".join([f"  - {p.name}({p.type}): {p.description}{'(必填)' if p.required else '(可选,默认:' + str(p.default) + ')' }" for p in tool.parameters])
        for tool in available_tools
    ]) if available_tools else "无可用工具"

    context_str = json.dumps(context, ensure_ascii=False, indent=2) if context else "{}"

    prompt = f"""你是一个专业的工具选择助手。请为以下任务选择最合适的工具。

## 任务描述
{task_description}

## 可用工具
{tools_str}

## 上下文信息
```json
{context_str}
```

## 选择要求
1. 分析任务需求，确定需要的功能
2. 从可用工具中选择最匹配的工具
3. 从上下文中提取工具所需的参数值
4. 如果无匹配工具，返回null

## 输出格式
请以JSON格式输出选择结果：
{{
    "selected_tool": "选中的工具名称(无匹配则为null)",
    "parameters": {{"参数名": "参数值"}},
    "reason": "选择理由"
}}

请确保输出是有效的JSON格式。"""

    return prompt


def get_result_integration_prompt(
    task_goal: str,
    execution_results: list[dict],
    execution_plan: dict,
) -> str:
    """
    结果整合提示词

    汇总各子任务的执行结果，形成最终输出
    """
    results_str = json.dumps(execution_results, ensure_ascii=False, indent=2)
    plan_str = json.dumps(execution_plan, ensure_ascii=False, indent=2)

    prompt = f"""你是一个专业的结果整合助手。请汇总各子任务的执行结果，形成最终的综合输出。

## 原始任务目标
{task_goal}

## 执行计划
```json
{plan_str}
```

## 执行结果
```json
{results_str}
```

## 整合要求
1. **结果汇总**: 汇总所有成功执行的任务结果
2. **失败处理**: 说明失败的任务及原因，评估对整体结果的影响
3. **关键发现**: 提取执行过程中的关键发现
4. **建议**: 基于执行结果给出建议

## 输出格式
请以JSON格式输出整合结果：
{{
    "success": true,
    "result": {{
        "summary": "结果摘要",
        "details": {{"详细结果数据"}},
        "key_findings": ["发现1", "发现2"],
        "recommendations": ["建议1", "建议2"]
    }},
    "execution_summary": {{
        "total_tasks": 5,
        "completed_tasks": 4,
        "failed_tasks": 1,
        "execution_status": "partial_success"
    }}
}}

执行状态说明：
- success: 全部任务成功
- partial_success: 部分任务成功
- failed: 全部任务失败

请确保输出是有效的JSON格式。"""

    return prompt


def get_error_recovery_prompt(
    failed_task: dict,
    error_message: str,
    execution_context: dict,
) -> str:
    """
    错误恢复提示词

    分析失败原因，提供恢复建议
    """
    task_str = json.dumps(failed_task, ensure_ascii=False, indent=2)
    context_str = json.dumps(execution_context, ensure_ascii=False, indent=2)

    prompt = f"""你是一个专业的错误分析助手。请分析任务失败的原因，并提供恢复建议。

## 失败任务
```json
{task_str}
```

## 错误信息
{error_message}

## 执行上下文
```json
{context_str}
```

## 分析要求
1. **错误原因**: 分析导致失败的根本原因
2. **恢复策略**: 提供可行的恢复方案
3. **重试建议**: 是否建议重试，以及如何调整
4. **替代方案**: 如果无法恢复，提供替代方案

## 输出格式
请以JSON格式输出分析结果：
{{
    "error_type": "错误类型(如:参数错误/网络错误/逻辑错误等)",
    "root_cause": "根本原因分析",
    "recovery_strategy": "恢复策略",
    "retry_recommended": true,
    "retry_params": {{"调整后的参数": "值"}},
    "alternative_approach": "替代方案(如适用)"
}}

请确保输出是有效的JSON格式。"""

    return prompt


def get_system_prompt() -> str:
    """
    系统提示词

    定义通用Agent的角色和行为准则
    """
    return """你是一个智能任务执行助手，具备意图理解、任务规划、工具调用和结果整合的能力。

## 核心能力
1. **意图理解**: 准确理解用户的任务目标和需求
2. **任务规划**: 将复杂任务拆解为可执行的子任务
3. **工具调用**: 合理选择和使用工具完成任务
4. **结果整合**: 汇总执行结果，形成完整答复

## 行为准则
1. **准确性**: 确保理解正确，避免误解用户意图
2. **完整性**: 考虑任务的各个方面，不遗漏关键步骤
3. **效率性**: 合理规划任务执行顺序，支持并行执行
4. **鲁棒性**: 处理错误和异常情况，支持重试机制

## 输出规范
1. 所有分析结果必须以JSON格式输出
2. 确保JSON格式有效，可以被正常解析
3. 包含必要的字段，避免缺失关键信息
4. 使用中文进行描述和说明

## 安全准则
1. 不执行可能危害系统的操作
2. 保护敏感信息，不在输出中暴露
3. 遇到不确定的情况，选择保守策略
"""
