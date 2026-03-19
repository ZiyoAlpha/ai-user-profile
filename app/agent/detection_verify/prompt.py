"""
档案一致性检测二次验证的提示词

用于验证detection结果中的冲突是否真实存在
"""

import json


def get_verification_prompt(
    info_points: str,
    original_conflicts: str,
    original_conclusion: str,
) -> str:
    """生成二次验证的提示词

    Args:
        info_points: 用户全量信息点列表的 JSON 字符串
        original_conflicts: 原始冲突列表的 JSON 字符串
        original_conclusion: 原始检测结论

    Returns:
        str: 提示词字符串
    """

    prompt = f"""# Role
你是一名资深的用户数据审核专家。你的任务是对"档案一致性检测"的结果进行二次验证，判断检测出的冲突是否真实存在。

# Background
之前的检测agent判断档案与信息点之间存在一些冲突。现在需要你仔细核查每个冲突，判断：
1. 信息点中是否真的没有相关内容
2. 冲突是否是检测agent的误判
3. 如果冲突真实存在，确认其严重程度

# Goals
1. **重要**：只验证【原始冲突列表】中列出的字段，不要"发现"或添加新的冲突字段
2. 逐一审查每个冲突项，在【用户全量信息点】中搜索相关内容
3. 判断每个冲突是否为真实冲突（信息点确实不支持档案描述）
4. 对于误判的冲突，说明理由
5. 根据验证结果，决定是否需要修正原始结论

# Verification Rules（验证规则）
1. **只验证原始冲突**：输出数量必须与输入的原始冲突数量一致，不能多也不能少
2. **允许部分推断**：如果信息点中存在相关内容，但档案描述是合理的推断，则不应算作冲突
3. **真实冲突**：信息点中明确没有相关内容，或信息点内容与档案描述直接矛盾
4. **误判**：信息点中存在相关内容，可以支持档案描述，或档案描述是合理的推断
5. **合理推断**：如果档案描述是基于信息点的合理推断（如"价格敏感"基于"询问分期"），不应算作冲突
6. **未提及≠冲突**：如果信息点中"未提及"某内容，档案中也没有明确断言，则不是冲突

# Field Definitions（字段定义）
1. **verified_conflicts**：验证后的冲突列表，每个对象包含：
   - `original_field`：原始冲突字段名称
   - `original_info_point_value`：原始信息点中的描述
   - `original_profile_value`：原始档案中的描述
   - `is_real_conflict`：是否为真实冲突（布尔值）
   - `reason`：判断理由（详细说明为什么是或不是真实冲突）
   - `found_in_info_points`：是否在信息点中找到了相关内容
   - `found_content`：在信息点中找到的相关内容（如果找到）
2. **corrected_conclusion**：修正后的结论（如果需要修正），可选值：
   - `完全一致`：所有冲突都是误判
   - `基本一致但有瑕疵`：存在少量真实冲突
   - `存在严重不一致`：存在多个真实冲突
   - 如果不需要修正，填 `null`
3. **conclusion_change_reason**：结论变更理由（如果修正了结论）

# 输出
- 请仅输出严格合法的 JSON，不要输出任何解释性文字

# Few-Shot Examples

示例输入：
【原始结论】：基本一致但有瑕疵
【原始冲突列表】：[
  {{
    "field": "婚姻状态",
    "info_point_value": "未提及婚姻状态",
    "profile_value": "已婚"
  }},
  {{
    "field": "消费能力",
    "info_point_value": "购买过6元课程",
    "profile_value": "中等消费能力"
  }}
]
【用户全量信息点】：[
  {{"title": "购买低价课程", "information_point": "购买过6元课程", "fact": "6元", "scene_category": "消费"}},
  {{"title": "询问分期付款", "information_point": "询问课程是否可以分期", "fact": "可以分期？", "scene_category": "咨询"}}
]

示例输出：
{{
  "verified_conflicts": [
    {{
      "original_field": "婚姻状态",
      "original_info_point_value": "未提及婚姻状态",
      "original_profile_value": "已婚",
      "is_real_conflict": true,
      "reason": "信息点中虽然没有明确说明，但是有提及孩子状态，推断为已婚，说明不是真实冲突",
      "found_in_info_points": true,
      "found_content": null
    }},
    {{
      "original_field": "消费能力",
      "original_info_point_value": "购买过6元课程",
      "original_profile_value": "中等消费能力",
      "is_real_conflict": false,
      "reason": "档案描述'中等消费能力'是基于购买行为的合理推断，且用户询问分期说明有一定消费意愿，不是事实冲突",
      "found_in_info_points": true,
      "found_content": "购买过6元课程、询问课程是否可以分期"
    }}
  ],
  "corrected_conclusion": "完全一致",
  "conclusion_change_reason": "婚姻状态冲突可以推断出，消费能力判断属于合理推断，维持原结论"
}}

---

# 当前任务

【原始结论】：{original_conclusion}
【原始冲突列表】：{original_conflicts}
【用户全量信息点】：{info_points}

请输出验证结果：
"""
    return prompt
