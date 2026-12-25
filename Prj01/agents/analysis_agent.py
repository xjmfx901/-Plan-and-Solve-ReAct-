"""AnalysisAgent：逐个执行子任务，返回结构化结论。"""
from __future__ import annotations

import json

from agent_core import ReActAgent, parse_json_result
from llm_client import LLMClient
from tools.registry import ToolRegistry
from .prompts import ANALYSIS_SYSTEM_PROMPT, REACT_INSTRUCTION_TEMPLATE


class AnalysisAgent:
    def __init__(self, registry: ToolRegistry, llm_client: LLMClient, max_steps: int = 8):
        self.registry = registry
        self.llm = llm_client
        self.max_steps = max_steps

    def run(
        self,
        task: dict,
        current_path: str,
        previous_results: list[dict],
        goal: str,
        logs: list[dict],
    ) -> dict:
        task_id = task.get("id", "T?")

        # 之前结果摘要
        prev_lines = []
        for r in previous_results:
            try:
                findings = r.get("findings") or []
                short = "; ".join(str(f) for f in findings[:2]) if findings else ""
                prev_lines.append(
                    f"- {r.get('task_id', '?')}: {r.get('status', '?')} - {short}"
                )
            except Exception:
                continue
        prev_summary = "\n".join(prev_lines) if prev_lines else "无"

        tools_desc = self.registry.list_descriptions()
        react_inst = REACT_INSTRUCTION_TEMPLATE.format(tools_description=tools_desc)

        system_prompt = ANALYSIS_SYSTEM_PROMPT.format(
            react_instruction=react_inst,
            task_json=json.dumps(task, ensure_ascii=False, indent=2),
            current_path=current_path,
            previous_results=prev_summary,
            goal=goal,
        )

        user_message = (
            f"当前任务 ID：{task_id}\n"
            f"当前数据文件：{current_path}\n"
            "请开始执行任务并输出 Final Answer JSON。"
        )

        agent = ReActAgent(
            name=f"AnalysisAgent-{task_id}",
            system_prompt=system_prompt,
            registry=self.registry,
            llm_client=self.llm,
            max_steps=self.max_steps,
        )
        final_text = agent.run(user_message, logs)

        result = parse_json_result(final_text)
        if not isinstance(result, dict):
            return {
                "task_id": task_id,
                "status": "failed",
                "findings": ["无法解析智能体最终输出"],
                "metrics": {},
                "charts": [],
                "cleaned_path": None,
            }

        # 补齐 schema
        result.setdefault("task_id", task_id)
        result.setdefault("status", "success")
        if not isinstance(result.get("findings"), list):
            result["findings"] = [str(result.get("findings", ""))]
        if not isinstance(result.get("metrics"), dict):
            result["metrics"] = {}
        if not isinstance(result.get("charts"), list):
            result["charts"] = []
        result.setdefault("cleaned_path", None)

        # 校验 charts 格式
        cleaned_charts = []
        for c in result["charts"]:
            if isinstance(c, dict) and c.get("png_path"):
                cleaned_charts.append(
                    {
                        "chart_id": str(c.get("chart_id", "")),
                        "png_path": str(c.get("png_path", "")),
                        "html_path": str(c.get("html_path", "")),
                        "title": str(c.get("title", "")),
                    }
                )
        result["charts"] = cleaned_charts
        return result