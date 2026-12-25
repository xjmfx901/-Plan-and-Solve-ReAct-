"""主流程编排：Plan → Analysis(循环) → Report，产出全部工件与日志。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime

from dotenv import load_dotenv


# ---------------- 状态 ----------------
@dataclass
class AnalysisState:
    input_path: str
    current_path: str
    goal: str
    data_summary: str = ""
    quality_report: dict = field(default_factory=dict)
    plan: list = field(default_factory=list)
    task_results: list = field(default_factory=list)
    charts: list = field(default_factory=list)
    report_md: str = ""
    logs: list = field(default_factory=list)


# ---------------- 辅助 ----------------
def save_json(path: str, obj) -> None:
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    except Exception:
        pass
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)


def save_text(path: str, text: str) -> None:
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    except Exception:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def create_registry():
    from tools.registry import ToolRegistry
    from tools.data_loader import DataLoaderTool
    from tools.data_quality import DataQualityTool
    from tools.data_cleaner import DataCleanerTool
    from tools.data_statistics import DataStatisticsTool
    from tools.correlation_analysis import CorrelationAnalysisTool
    from tools.chart_generator import ChartGeneratorTool

    registry = ToolRegistry()
    registry.register(DataLoaderTool())
    registry.register(DataQualityTool())
    registry.register(DataCleanerTool())
    registry.register(DataStatisticsTool())
    registry.register(CorrelationAnalysisTool())
    registry.register(ChartGeneratorTool())
    return registry


# ---------------- 命令行 ----------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="智能数据分析师 Agent（Plan-and-Solve 多智能体）"
    )
    parser.add_argument("--input", required=True, help="输入数据文件路径（CSV/Excel）")
    parser.add_argument("--goal", required=True, help="用户分析目标")
    parser.add_argument(
        "--output-dir", default="outputs", help="输出目录（默认 outputs）"
    )
    return parser.parse_args()


# ---------------- 主流程 ----------------
def main():
    args = parse_args()

    # 检查输入
    if not os.path.exists(args.input):
        print(f"错误：输入文件不存在: {args.input}")
        sys.exit(1)

    output_dir = args.output_dir
    charts_dir = os.path.join(output_dir, "charts")
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(charts_dir, exist_ok=True)

    # 加载 LLM 配置
    load_dotenv()
    api_key = os.getenv("LLM_API_KEY", "")
    base_url = os.getenv("LLM_BASE_URL", "")
    model = os.getenv("LLM_MODEL", "")

    if not api_key:
        print(
            "错误：未设置 LLM_API_KEY。请在 .env 中配置或设置环境变量 LLM_API_KEY。"
        )
        sys.exit(1)

    print(f"输入文件: {args.input}")
    print(f"分析目标: {args.goal}")
    print(f"LLM 模型: {model}")
    print(f"输出目录: {output_dir}")
    print("-" * 60)

    # 初始化
    from llm_client import LLMClient
    from agents.plan_agent import PlanAgent
    from agents.analysis_agent import AnalysisAgent
    from agents.report_agent import ReportAgent

    llm = LLMClient(
        api_key=api_key,
        base_url=base_url,
        model=model,
        max_retries=3,
        timeout=60,
    )
    registry = create_registry()

    state = AnalysisState(
        input_path=args.input,
        current_path=args.input,
        goal=args.goal,
    )

    # ---------- 阶段 1: Plan ----------
    print("[1/3] PlanAgent 正在探查数据并制定计划 ...")
    try:
        plan_agent = PlanAgent(registry, llm, max_steps=6)
        plan_result = plan_agent.run(state.goal, state.input_path, state.logs)
    except Exception as e:
        print(f"PlanAgent 执行失败: {e}")
        sys.exit(1)

    state.plan = plan_result.get("tasks", [])
    state.data_summary = plan_result.get("data_summary", "")

    save_json(os.path.join(output_dir, "plan.json"), plan_result)
    print(f"  -> 计划生成 {len(state.plan)} 个任务，已保存 {output_dir}/plan.json")

    if not state.plan:
        print("错误：计划为空，无法继续。")
        sys.exit(1)

    # ---------- 阶段 2: Analysis ----------
    print(f"[2/3] AnalysisAgent 逐个执行 {len(state.plan)} 个任务 ...")
    for task in state.plan:
        tid = task.get("id", "T?")
        tname = task.get("name", "")
        print(f"  -> 执行 {tid}: {tname}")

        try:
            analysis_agent = AnalysisAgent(registry, llm, max_steps=8)
            result = analysis_agent.run(
                task=task,
                current_path=state.current_path,
                previous_results=state.task_results,
                goal=state.goal,
                logs=state.logs,
            )
        except Exception as e:
            print(f"     AnalysisAgent 异常: {e}")
            result = {
                "task_id": tid,
                "status": "failed",
                "findings": [f"执行异常: {e}"],
                "metrics": {},
                "charts": [],
                "cleaned_path": None,
            }

        state.task_results.append(result)

        if result.get("cleaned_path"):
            state.current_path = result["cleaned_path"]
            print(f"     cleaned_path 更新为: {state.current_path}")

        if result.get("charts"):
            state.charts.extend(result["charts"])
            print(f"     生成图表 {len(result['charts'])} 张")

        save_json(
            os.path.join(output_dir, "analysis_results.json"),
            state.task_results,
        )

    # ---------- 阶段 3: Report ----------
    print("[3/3] ReportAgent 正在撰写报告 ...")

    # 收集 quality_report（从 task_results 中提取，或置空）
    for r in state.task_results:
        metrics = r.get("metrics") or {}
        if isinstance(metrics, dict) and metrics.get("quality_report"):
            state.quality_report = metrics["quality_report"]
            break

    try:
        report_agent = ReportAgent(llm)
        report_md = report_agent.run(
            goal=state.goal,
            data_summary=state.data_summary,
            quality_report=state.quality_report,
            task_results=state.task_results,
            charts=state.charts,
            logs=state.logs,
        )
    except Exception as e:
        print(f"ReportAgent 失败: {e}")
        report_md = f"# 数据分析报告\n\n报告生成失败: {e}\n"

    state.report_md = report_md
    save_text(os.path.join(output_dir, "report.md"), report_md)

    # ---------- 保存日志 ----------
    save_json(os.path.join(output_dir, "run_log.json"), state.logs)

    print("-" * 60)
    print(f"✅ 完成！")
    print(f"  报告:       {os.path.join(output_dir, 'report.md')}")
    print(f"  计划:       {os.path.join(output_dir, 'plan.json')}")
    print(f"  中间结果:   {os.path.join(output_dir, 'analysis_results.json')}")
    print(f"  运行日志:   {os.path.join(output_dir, 'run_log.json')}")
    print(f"  图表目录:   {charts_dir}")
    print(f"  图表数量:   {len(state.charts)}")


if __name__ == "__main__":
    main()