"""Recognize explicit user requests only; never inspect notice or assistant text."""
import re


def requests_plan(text):
    if not isinstance(text,str):return False
    value=text.strip()
    if re.search(r'(?:不要|不用|不必|先别|暂不|别|不需要).{0,30}(?:计划|任务清单|行动步骤|日程)',value):return False
    if re.search(r"\b(?:do not|don't|no need to)\b.{0,80}\b(?:plan|schedule|task list)\b",value,re.I):return False
    value=re.sub(r'[“「『"].{0,200}?[”」』"]','',value)
    if re.search(r'(?:解释|分析|评价|评估|比较|讨论|翻译|介绍|说明|了解|告诉我|教我|如何|怎么|为什么).{0,60}(?:计划|任务清单|行动步骤|日程)',value):return False
    if re.search(r'\b(?:explain|discuss|translate|describe|how|why|what)\b.{0,80}\b(?:plan|schedule|task list)\b',value,re.I):return False
    return bool(re.search(r'(?:帮我|请|麻烦|给我|替我|为我|我要|我想|我需要).{0,20}(?:制定|生成|创建|做|写|安排|规划|列出).{0,30}(?:计划|任务清单|行动步骤|日程)',value)
                or re.search(r'^(?:生成|制定|创建|做|安排|规划).{0,30}(?:计划|任务清单|行动步骤|日程)',value)
                or re.search(r'(?:帮我|给我|为我).{0,30}(?:学习计划|行动计划|任务清单|准备计划|复习计划|训练计划|旅行计划|日程安排)',value)
                or re.search(r'^(?:(?:please|can you|could you|would you|help me|I want to|I need to)\s+)*(?:make|create|generate|draft|build)\b.{0,80}\b(?:plan|schedule|task list)\b',value,re.I))
