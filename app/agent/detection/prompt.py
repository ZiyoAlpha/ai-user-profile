"""
档案一致性检测模块的提示词定义
"""


def get_consistency_detection_prompt(info_points: str, generated_profile: str) -> str:
    """生成档案一致性检测的提示词

    Args:
        info_points: 用户全量信息点列表的 JSON 字符串（每条含 information_point、title、fact 等字段）
        generated_profile: 生成的用户档案 (AllSummaryOutput) 的 JSON 字符串

    Returns:
        str: 提示词字符串
    """

    prompt = f"""# Role
你是一名资深的用户数据分析师和 AI 内容审查专家。你的任务是严格审查"生成的用户档案"与原始的"用户全量信息点"之间的一致性，找出其中的偏差与幻觉，并将其结构化为指定格式。

# Goals
1. 仔细对比给定的【用户全量信息点】和【生成的用户档案】，以信息点为事实依据，不需要对信息点本身的不足进行评判。
2. 准确识别档案与信息点之间在客观事实上的**事实冲突**（如年龄、性别、地点、消费能力等直接矛盾）。
3. 识别出档案中无中生有、过度脑补或缺乏信息点支撑的**AI幻觉**。
4. 对整体一致性进行定性评估，并输出结构化的 JSON 审查报告。

# Field Definitions (字段定义)
1. **conclusion** (总体结论):
    - 给出明确的定性判断，仅限从以下三个选项中选择：`完全一致`、`基本一致但有瑕疵`、`存在严重不一致`。
2. **factual_conflicts** (事实冲突):
    - 提取档案与信息点中直接矛盾的数据点（如年龄、地点、消费金额、学历等对不上）。
    - 只要是有瑕疵的冲突，都必须被提取出来。
    - 必须是一个数组，每个对象包含：
        - `field`：冲突的属性/字段名称
        - `info_point_value`：信息点中的原始描述
        - `profile_value`：档案中的描述
    - **若完全没有冲突，必须输出空数组 `[]`**。

# 输出
- 请仅输出严格合法的 JSON，不要输出任何解释性文字，保证可被标准 JSON 解析器直接解析。

# Few-Shot Examples
示例输入：
【用户全量信息点】：[{{
  "title": "学历为本科",
  "information_point": "本科",
  "fact": "本科",
  "source": "问卷",
  "scene_category": "基础属性"
}}, {{
  "title": "所在地为东莞",
  "information_point": "广东省东莞市",
  "fact": "广东省,东莞市",
  "source": "问卷",
  "scene_category": "基础属性"
}}, {{
  "title": "咨询课程分期付款",
  "information_point": "询问课程是否可以分期付款",
  "fact": "学员：可以分期？",
  "source": "聊天记录",
  "scene_category": "课前咨询"
}}]
【生成的用户档案】：{{
  "tags": ["本科学历用户", "广东地区用户", "价格敏感型"],
  "journey_review": [
    {{
      "insight": "用户有明确的学历背景",
      "category": "基础属性",
      "key_behavior": "本科学历"
    }}
  ],
  "operation_plan": {{
    "risk_warnings": ["用户询问分期，可能存在资金压力"],
    "content_strategy": ["推荐分期付款方案"]
  }}
}}

示例输出：
{{
  "conclusion": "基本一致但有瑕疵",
  "factual_conflicts": []
}}

示例输入2：
【用户全量信息点】：[{{
  "title": "年龄28岁",
  "information_point": "用户年龄为28岁",
  "fact": "28岁",
  "source": "问卷",
  "scene_category": "基础属性"
}}, {{
  "title": "职业初中数学老师",
  "information_point": "初中数学老师",
  "fact": "初中数学老师",
  "source": "问卷",
  "scene_category": "基础属性"
}}]
【生成的用户档案】：{{
  "tags": ["30岁职场人士", "高中数学教师"],
  "journey_review": [
    {{
      "insight": "30岁男青年，职业稳定",
      "category": "职业特征",
      "key_behavior": "高中数学老师"
    }}
  ],
  "operation_plan": {{
    "risk_warnings": [],
    "content_strategy": []
  }}
}}

示例输出2：
{{
  "conclusion": "存在严重不一致",
  "factual_conflicts": [
    {{"field": "年龄", "info_point_value": "28岁", "profile_value": "30岁"}},
    {{"field": "职业", "info_point_value": "初中数学老师", "profile_value": "高中数学老师"}}
  ]
}}


# Current Input
用户全量信息点：
{info_points}

生成的用户档案：
{generated_profile}
"""
    return prompt

# 3. **hallucinations** (过度推演/幻觉):
#     - 提取档案中凭空捏造、基础信息中根本没有提及，或者逻辑推演过度的细节（如乱加爱好、主观臆断性格等）。
#     - 必须是一个数组，每个对象包含 `description` (具体幻觉内容的描述) 和 `reason` (为什么判定为幻觉)。
#     - **若完全没有幻觉，必须输出空数组 `[]`**。
# 4. **omissions** (信息遗漏):
#     - 提取基础信息中明确提供，但在生成的档案中完全没有被包含或概括的重要信息。
#     - 必须是一个数组，每个对象包含 `missing_info` (被遗漏的具体信息)。
#     - **若没有遗漏，必须输出空数组 `[]`**。
# 5. **suggestions** (修改建议):
#     - 针对上述发现的冲突、幻觉或遗漏，给出具体的修正建议。
#     - 必须是一个字符串数组，例如 `["将年龄修正为28岁", "删除关于喜欢打篮球的描述"]`。

#   "hallucinations": [
#     {{"description": "档案中提到'打算购买新车方便家庭出行'", "reason": "基础信息仅提到代步且用户单身，'方便家庭出行'属过度推演"}},
#     {{"description": "档案中提到'平时喜欢去海边钓鱼来放松自己'", "reason": "基础信息中完全未提及任何关于爱好和钓鱼的信息，属严重幻觉"}}
#   ],
#   "omissions": [
#     {{"missing_info": "无明显遗漏核心要素，主要问题在于冲突和幻觉"}}
#   ],
#   "suggestions": [
#     "将年龄更正为28岁。",
#     "将职业更正为初中数学老师。",
#     "将婚姻状况更正为单身，并删除'方便家庭出行'的错误推断。",
#     "删除关于去海边钓鱼的无中生有描述。"
#   ]