"""ReportAgent：汇总分析结果生成 Markdown 报告。"""
from __future__ import annotations

import json

from llm_client import LLMClient
from .prompts import REPORT_SYSTEM_PROMPT


class ReportAgent:
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def run(
        self,
        goal: str,
        data_summary: str,
        quality_report: dict,
        task_results: list[dict],
        charts: list[dict],
        logs: list[dict],
    ) -> str:
        try:
            task_results_json = json.dumps(
                task_results, ensure_ascii=False, indent=2
            )
        except Exception:
            task_results_json = str(task_results)

        try:
            charts_json = json.dumps(charts, ensure_ascii=False, indent=2)
        except Exception:
            charts_json = str(charts)

        try:
            quality_str = json.dumps(
                quality_report or {}, ensure_ascii=False, indent=2
            )
        except Exception:
            quality_str = str(quality_report)

        system_prompt = REPORT_SYSTEM_PROMPT.format(
            goal=goal,
            data_summary=data_summary or "",
            quality_report=quality_str,
            task_results_json=task_results_json,
            charts_json=charts_json,
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": "请根据上述结构化结果，撰写完整的中文 Markdown 报告。",
            },
        ]

        try:
            content, usage = self.llm.chat(messages, temperature=0.4, max_tokens=4000)
        except Exception as e:
            content = (
                "# 数据分析报告\n\n"
                "## 1. 分析背景与目标\n"
                f"{goal}\n\n"
                "## 2. 数据概况\n"
                f"{data_summary}\n\n"
                "## 3. 数据质量与清洗\n"
                "（报告生成失败）\n\n"
                "## 4. 关键发现\n"
                "（报告生成失败）\n\n"
                "## 5. 结论与建议\n"
                f"LLM 调用失败: {e}\n\n"
                "## 6. 附录：方法与指标说明\n"
                "见 outputs/ 目录下其他产物。\n"
            )

        logs.append(
            {
                "time": __import__("datetime").datetime.now().isoformat(),
                "agent": "ReportAgent",
                "step": 1,
                "thought": "",
                "action": None,
                "action_input": None,
                "observation_summary": f"report_len={len(content)}",
                "llm_usage": usage if isinstance(usage, dict) else {},
            }
        )

        return content or ""