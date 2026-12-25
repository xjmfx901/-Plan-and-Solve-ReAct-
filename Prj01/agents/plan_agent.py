"""PlanAgent：使用 ReAct 循环探查数据并制定 3—5 个任务计划。"""
from __future__ import annotations

from agent_core import ReActAgent, parse_json_result
from llm_client import LLMClient
from tools.registry import ToolRegistry
from .prompts import PLAN_SYSTEM_PROMPT, REACT_INSTRUCTION_TEMPLATE


# 当 LLM 输出无法解析为合法 JSON 时的兜底计划
DEFAULT_PLAN = {
    "data_summary": "未生成数据概览",
    "tasks": [
        {
            "id": "T1",
            "name": "数据质量诊断与清洗",
            "goal": "检查缺失、重复、异常，给出清洗动作并输出清洗后文件",
            "tools": ["data_quality", "data_cleaner"],
            "expected_output": "质量报告和 cleaned_path",
        },
        {
            "id": "T2",
            "name": "描述性统计",
            "goal": "计算数值列统计和类别列频次",
            "tools": ["data_statistics"],
            "expected_output": "数值与类别统计结果",
        },
        {
            "id": "T3",
            "name": "关键图表分析",
            "goal": "生成分组对比或趋势图表",
            "tools": ["chart_generator"],
            "expected_output": "至少一张图表",
        },
    ],
}


class PlanAgent:
    """规划智能体：探查数据 -> 拆解任务 -> 输出 plan JSON。"""

    def __init__(self, registry: ToolRegistry, llm_client: LLMClient, max_steps: int = 6):
        self.registry = registry
        self.llm = llm_client
        self.max_steps = max_steps

    def run(self, goal: str, input_path: str, logs: list[dict]) -> dict:
        """执行规划：返回 {"data_summary": str, "tasks": [...]}"""
        tools_desc = self.registry.list_descriptions()
        react_inst = REACT_INSTRUCTION_TEMPLATE.format(tools_description=tools_desc)

        system_prompt = PLAN_SYSTEM_PROMPT.format(
            react_instruction=react_inst,
            goal=goal,
            input_path=input_path,
        )

        user_message = (
            f"数据文件：{input_path}\n"
            f"用户分析目标：{goal}\n"
            "请先探查数据，再输出 Final Answer JSON（含 data_summary 和 tasks）。"
        )

        agent = ReActAgent(
            name="PlanAgent",
            system_prompt=system_prompt,
            registry=self.registry,
            llm_client=self.llm,
            max_steps=self.max_steps,
        )
        final_text = agent.run(user_message, logs)

        result = parse_json_result(final_text)
        if not result or "tasks" not in result or not isinstance(result.get("tasks"), list):
            print("  [PlanAgent] 解析失败，使用默认计划")
            return DEFAULT_PLAN

        # 简单校验：过滤非 dict 任务，至少保留 1 个
        tasks = [t for t in result["tasks"] if isinstance(t, dict)]
        if len(tasks) < 1:
            print("  [PlanAgent] 任务列表为空，使用默认计划")
            return DEFAULT_PLAN

        result["tasks"] = tasks
        result.setdefault("data_summary", "")
        return result