"""chart_generator 工具：根据字段与意图生成图表（PNG + ECharts HTML）。"""
from __future__ import annotations

import json
import os
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

from .base import (
    BaseTool,
    detect_datetime_columns,
    fail,
    ok,
    read_dataframe,
    safe_float,
    to_jsonable,
)

# ---------------- 中文字体 ----------------
_CHINESE_FONT: str | None = None
_FONT_INITED = False


def _setup_chinese_font() -> str | None:
    global _CHINESE_FONT, _FONT_INITED
    if _FONT_INITED:
        return _CHINESE_FONT
    candidates = [
        "SimHei",
        "Microsoft YaHei",
        "PingFang SC",
        "Noto Sans CJK SC",
        "WenQuanYi Zen Hei",
        "Source Han Sans SC",
        "Heiti SC",
        "Arial Unicode MS",
    ]
    try:
        available = {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        available = set()
    for c in candidates:
        if c in available:
            plt.rcParams["font.sans-serif"] = [c, "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            _CHINESE_FONT = c
            _FONT_INITED = True
            return c
    plt.rcParams["axes.unicode_minus"] = False
    _CHINESE_FONT = None
    _FONT_INITED = True
    return None


# ---------------- 全局图表计数器 ----------------
_CHART_COUNTER = 0


def _next_chart_id(chart_type: str) -> str:
    global _CHART_COUNTER
    _CHART_COUNTER += 1
    return f"chart_{_CHART_COUNTER}_{chart_type}"


# ---------------- ECharts HTML 模板 ----------------
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
<style>
  body {{ margin: 16px; font-family: -apple-system, "Microsoft YaHei", sans-serif; }}
  h2 {{ text-align: center; color: #333; }}
  #main {{ width: 100%; height: 560px; }}
</style>
</head>
<body>
<h2>{title}</h2>
<div id="main"></div>
<script>
  var chart = echarts.init(document.getElementById('main'));
  var option = {option_json};
  chart.setOption(option);
  window.addEventListener('resize', function () {{ chart.resize(); }});
</script>
</body>
</html>
"""


def _agg_map(agg: str) -> str:
    a = (agg or "sum").lower()
    if a in ("mean", "avg"):
        return "mean"
    if a == "count":
        return "count"
    return "sum"


def _to_native_list(values):
    out = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        try:
            if pd.isna(v):
                out.append(None)
                continue
        except Exception:
            pass
        if isinstance(v, (np.integer,)):
            out.append(int(v))
        elif isinstance(v, (np.floating,)):
            out.append(float(v))
        elif isinstance(v, (int, float, str, bool)):
            out.append(v)
        else:
            out.append(str(v))
    return out


class ChartGeneratorTool(BaseTool):
    name = "chart_generator"
    description = (
        "根据字段与意图生成图表：支持 line/bar/pie/scatter/histogram/box，"
        "同时输出 PNG 与 ECharts HTML。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "数据文件路径"},
            "chart_type": {
                "type": "string",
                "description": "line|bar|pie|scatter|histogram|box",
            },
            "x": {"type": "string", "description": "X 轴字段"},
            "y": {"type": "string", "description": "Y 轴数值字段（可选）"},
            "group_by": {"type": "string", "description": "分组字段（可选）"},
            "agg": {"type": "string", "description": "sum|mean|count（默认 sum）"},
            "title": {"type": "string", "description": "图表标题（可选）"},
            "top_n": {"type": "integer", "description": "取前 N（默认 10）"},
            "output_dir": {"type": "string", "description": "输出目录（默认 outputs/charts）"},
        },
        "required": ["file_path", "chart_type", "x"],
    }

    def run(self, params: dict) -> dict:
        file_path = params.get("file_path")
        chart_type = (params.get("chart_type") or "").lower()
        x = params.get("x")
        y = params.get("y")
        group_by = params.get("group_by")
        agg = params.get("agg") or "sum"
        title = params.get("title") or f"{x} - {y or 'count'}"
        try:
            top_n = int(params.get("top_n") or 10)
        except Exception:
            top_n = 10
        output_dir = params.get("output_dir") or "outputs/charts"

        if chart_type not in ("line", "bar", "pie", "scatter", "histogram", "box"):
            return fail(f"不支持的 chart_type: {chart_type}")

        try:
            df = read_dataframe(file_path)
        except FileNotFoundError as e:
            return fail(str(e))
        except Exception as e:
            return fail(f"读取失败: {e}")

        if df is None or df.shape[0] == 0:
            return fail("数据为空，无法生成图表")

        if x not in df.columns:
            return fail(f"x 字段不存在: {x}")
        if y and y not in df.columns:
            return fail(f"y 字段不存在: {y}")
        if group_by and group_by not in df.columns:
            return fail(f"group_by 字段不存在: {group_by}")

        df = df.copy()

        # 尝试将 x 转为 datetime（对 line 排序有用）
        is_datetime_x = False
        try:
            if not pd.api.types.is_numeric_dtype(df[x]) and not pd.api.types.is_datetime64_any_dtype(df[x]):
                converted = pd.to_datetime(df[x], errors="coerce")
                if converted.notna().sum() > len(df) * 0.5:
                    df[x] = converted
                    is_datetime_x = True
            elif pd.api.types.is_datetime64_any_dtype(df[x]):
                is_datetime_x = True
        except Exception:
            pass

        # 分派
        try:
            if chart_type == "line":
                result = self._build_line(df, x, y, group_by, agg, title, top_n)
            elif chart_type == "bar":
                result = self._build_bar(df, x, y, group_by, agg, title, top_n)
            elif chart_type == "pie":
                result = self._build_pie(df, x, y, agg, title, top_n)
            elif chart_type == "scatter":
                result = self._build_scatter(df, x, y, title)
            elif chart_type == "histogram":
                result = self._build_histogram(df, x, title)
            elif chart_type == "box":
                result = self._build_box(df, x, y, title)
            else:
                return fail(f"未实现 chart_type: {chart_type}")
        except Exception as e:
            return fail(f"图表构建失败: {type(e).__name__}: {e}")

        if not result.get("ok"):
            return fail(result.get("error", "图表构建失败"))

        # 输出 PNG / HTML
        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            return fail(f"创建输出目录失败: {e}")

        chart_id = _next_chart_id(chart_type)
        png_path = os.path.join(output_dir, f"{chart_id}.png")
        html_path = os.path.join(output_dir, f"{chart_id}.html")

        _setup_chinese_font()

        # matplotlib 保存
        try:
            fig = result["fig"]
            fig.savefig(png_path, dpi=120, bbox_inches="tight")
            plt.close(fig)
        except Exception as e:
            try:
                plt.close("all")
            except Exception:
                pass
            return fail(f"保存 PNG 失败: {e}")

        # ECharts HTML
        try:
            option = result["option"]
            html = _HTML_TEMPLATE.format(
                title=title,
                option_json=json.dumps(option, ensure_ascii=False),
            )
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)
        except Exception as e:
            return fail(f"保存 HTML 失败: {e}")

        # data_preview
        preview = result.get("preview", [])
        preview = [
            {"x": to_jsonable(p.get("x")), "y": to_jsonable(p.get("y"))}
            for p in preview[:10]
        ]

        data = {
            "chart_id": chart_id,
            "png_path": png_path.replace("\\", "/"),
            "html_path": html_path.replace("\\", "/"),
            "title": title,
            "chart_type": chart_type,
            "data_preview": preview,
            "option": result["option"],
        }
        return ok(data)

    # ---------------- 各类型构建 ----------------

    def _build_line(self, df, x, y, group_by, agg, title, top_n):
        try:
            work = df.copy()
        except Exception:
            work = df

        # 删除 x / y 空值
        if y:
            work = work.dropna(subset=[x, y])
        else:
            work = work.dropna(subset=[x])

        if work.empty:
            return {"ok": False, "error": "有效数据为空"}

        agg_f = _agg_map(agg)

        if group_by:
            work = work.dropna(subset=[group_by])
            if y:
                grouped = work.groupby([x, group_by])[y].agg(agg_f).reset_index()
                val_col = y
            else:
                grouped = work.groupby([x, group_by]).size().reset_index(name="count")
                val_col = "count"
            try:
                pivot = grouped.pivot(index=x, columns=group_by, values=val_col)
            except Exception as e:
                return {"ok": False, "error": f"透视失败: {e}"}
            try:
                pivot = pivot.sort_index()
            except Exception:
                pass
            if pivot.empty:
                return {"ok": False, "error": "透视结果为空"}

            x_vals = [str(v) for v in pivot.index.tolist()]
            series_data = []
            for col in pivot.columns:
                col_vals = _to_native_list(pivot[col].tolist())
                series_data.append({"name": str(col), "values": col_vals})

            # matplotlib
            fig, ax = plt.subplots(figsize=(8, 5))
            for s in series_data:
                ax.plot(x_vals, s["values"], marker="o", label=s["name"])
            ax.set_title(title)
            ax.set_xlabel(str(x))
            ax.set_ylabel(str(y) if y else "count")
            ax.legend()
            plt.setp(ax.get_xticklabels(), rotation=45, ha="right")

            option = {
                "title": {"text": title, "left": "center"},
                "tooltip": {"trigger": "axis"},
                "legend": {"data": [s["name"] for s in series_data], "top": "bottom"},
                "xAxis": {"type": "category", "data": x_vals, "name": str(x)},
                "yAxis": {"type": "value", "name": str(y) if y else "count"},
                "series": [
                    {"name": s["name"], "type": "line", "smooth": True, "data": s["values"]}
                    for s in series_data
                ],
            }
            preview = []
            if series_data:
                for i in range(min(len(x_vals), 10)):
                    preview.append(
                        {"x": x_vals[i], "y": series_data[0]["values"][i]}
                    )
            return {"ok": True, "fig": fig, "option": option, "preview": preview}

        # 无分组
        if y:
            grouped = work.groupby(x)[y].agg(agg_f).reset_index()
        else:
            grouped = work.groupby(x).size().reset_index(name="count")
            y = "count"
            val_col = "count"
        try:
            grouped = grouped.sort_values(x)
        except Exception:
            pass

        x_vals = [str(v) for v in grouped[x].tolist()]
        y_vals = _to_native_list(grouped[y].tolist())

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.plot(x_vals, y_vals, marker="o")
        ax.set_title(title)
        ax.set_xlabel(str(x))
        ax.set_ylabel(str(y))
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": x_vals, "name": str(x)},
            "yAxis": {"type": "value", "name": str(y)},
            "series": [
                {"name": str(y), "type": "line", "smooth": True, "data": y_vals}
            ],
        }
        preview = [{"x": x_vals[i], "y": y_vals[i]} for i in range(min(len(x_vals), 10))]
        return {"ok": True, "fig": fig, "option": option, "preview": preview}

    def _build_bar(self, df, x, y, group_by, agg, title, top_n):
        work = df.copy()
        if y:
            work = work.dropna(subset=[x, y])
        else:
            work = work.dropna(subset=[x])
        if work.empty:
            return {"ok": False, "error": "有效数据为空"}

        agg_f = _agg_map(agg)

        if group_by:
            # 分类柱状图：按 x + group_by 分组，画分组柱
            work = work.dropna(subset=[group_by])
            if y:
                grouped = work.groupby([x, group_by])[y].agg(agg_f).reset_index()
                val_col = y
            else:
                grouped = work.groupby([x, group_by]).size().reset_index(name="count")
                val_col = "count"
            try:
                pivot = grouped.pivot(index=x, columns=group_by, values=val_col)
            except Exception as e:
                return {"ok": False, "error": f"透视失败: {e}"}
            pivot = pivot.fillna(0)
            if pivot.empty:
                return {"ok": False, "error": "透视结果为空"}

            x_vals = [str(v) for v in pivot.index.tolist()]
            series_data = []
            for col in pivot.columns:
                col_vals = _to_native_list(pivot[col].tolist())
                series_data.append({"name": str(col), "values": col_vals})

            fig, ax = plt.subplots(figsize=(8, 5))
            n_series = len(series_data)
            if n_series > 0:
                width = 0.8 / n_series
                x_pos = np.arange(len(x_vals))
                for idx, s in enumerate(series_data):
                    ax.bar(x_pos + idx * width - 0.4 + width / 2, s["values"], width=width, label=s["name"])
                ax.set_xticks(x_pos)
                ax.set_xticklabels(x_vals, rotation=45, ha="right")
            ax.set_title(title)
            ax.set_xlabel(str(x))
            ax.set_ylabel(str(y) if y else "count")
            ax.legend()

            option = {
                "title": {"text": title, "left": "center"},
                "tooltip": {"trigger": "axis"},
                "legend": {"data": [s["name"] for s in series_data], "top": "bottom"},
                "xAxis": {"type": "category", "data": x_vals, "name": str(x)},
                "yAxis": {"type": "value", "name": str(y) if y else "count"},
                "series": [
                    {"name": s["name"], "type": "bar", "data": s["values"]}
                    for s in series_data
                ],
            }
            preview = []
            if series_data:
                for i in range(min(len(x_vals), 10)):
                    preview.append({"x": x_vals[i], "y": series_data[0]["values"][i]})
            return {"ok": True, "fig": fig, "option": option, "preview": preview}

        # 无分组
        if y:
            grouped = work.groupby(x)[y].agg(agg_f).reset_index()
        else:
            grouped = work.groupby(x).size().reset_index(name="count")
            y = "count"

        try:
            grouped = grouped.sort_values(y, ascending=False).head(top_n)
        except Exception:
            grouped = grouped.head(top_n)

        x_vals = [str(v) for v in grouped[x].tolist()]
        y_vals = _to_native_list(grouped[y].tolist())

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.bar(x_vals, y_vals)
        ax.set_title(title)
        ax.set_xlabel(str(x))
        ax.set_ylabel(str(y))
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "data": x_vals, "name": str(x)},
            "yAxis": {"type": "value", "name": str(y)},
            "series": [{"name": str(y), "type": "bar", "data": y_vals}],
        }
        preview = [{"x": x_vals[i], "y": y_vals[i]} for i in range(min(len(x_vals), 10))]
        return {"ok": True, "fig": fig, "option": option, "preview": preview}

    def _build_pie(self, df, x, y, agg, title, top_n):
        work = df.copy()
        if y:
            work = work.dropna(subset=[x, y])
        else:
            work = work.dropna(subset=[x])
        if work.empty:
            return {"ok": False, "error": "有效数据为空"}

        agg_f = _agg_map(agg)
        if y:
            grouped = work.groupby(x)[y].agg(agg_f).reset_index()
        else:
            grouped = work.groupby(x).size().reset_index(name="count")
            y = "count"
        try:
            grouped = grouped.sort_values(y, ascending=False).head(top_n)
        except Exception:
            grouped = grouped.head(top_n)

        x_vals = [str(v) for v in grouped[x].tolist()]
        y_vals = _to_native_list(grouped[y].tolist())

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.pie(y_vals, labels=x_vals, autopct="%1.1f%%")
        ax.set_title(title)

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
            "legend": {"top": "bottom"},
            "series": [
                {
                    "name": str(y),
                    "type": "pie",
                    "radius": "60%",
                    "center": ["50%", "45%"],
                    "data": [
                        {"name": x_vals[i], "value": y_vals[i]}
                        for i in range(len(x_vals))
                    ],
                }
            ],
        }
        preview = [{"x": x_vals[i], "y": y_vals[i]} for i in range(min(len(x_vals), 10))]
        return {"ok": True, "fig": fig, "option": option, "preview": preview}

    def _build_scatter(self, df, x, y, title):
        if not y:
            return {"ok": False, "error": "scatter 图需要提供 y 参数"}
        work = df.copy()
        work = work.dropna(subset=[x, y])
        if work.empty:
            return {"ok": False, "error": "有效数据为空"}
        try:
            xv = pd.to_numeric(work[x], errors="coerce")
            yv = pd.to_numeric(work[y], errors="coerce")
            mask = xv.notna() & yv.notna()
            xv = xv[mask]
            yv = yv[mask]
        except Exception as e:
            return {"ok": False, "error": f"scatter 类型转换失败: {e}"}
        if len(xv) == 0:
            return {"ok": False, "error": "scatter x/y 数值均无效"}
        x_list = [float(v) for v in xv.tolist()]
        y_list = [float(v) for v in yv.tolist()]

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.scatter(x_list, y_list, alpha=0.6)
        ax.set_title(title)
        ax.set_xlabel(str(x))
        ax.set_ylabel(str(y))

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "item"},
            "xAxis": {"type": "value", "name": str(x), "scale": True},
            "yAxis": {"type": "value", "name": str(y), "scale": True},
            "series": [
                {
                    "name": f"{x} vs {y}",
                    "type": "scatter",
                    "data": [[x_list[i], y_list[i]] for i in range(len(x_list))],
                }
            ],
        }
        preview = [{"x": x_list[i], "y": y_list[i]} for i in range(min(len(x_list), 10))]
        return {"ok": True, "fig": fig, "option": option, "preview": preview}

    def _build_histogram(self, df, x, title):
        try:
            vals = pd.to_numeric(df[x], errors="coerce").dropna().astype(float)
        except Exception as e:
            return {"ok": False, "error": f"histogram 要求 x 为数值列: {e}"}
        if len(vals) == 0:
            return {"ok": False, "error": "x 列没有有效数值"}
        arr = vals.values

        counts, bins = np.histogram(arr, bins=20)
        labels = []
        for i in range(len(counts)):
            labels.append(f"{bins[i]:.1f}~{bins[i+1]:.1f}")
        counts_list = [int(c) for c in counts.tolist()]

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.hist(arr, bins=20)
        ax.set_title(title)
        ax.set_xlabel(str(x))
        ax.set_ylabel("频数")

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "axis"},
            "xAxis": {
                "type": "category",
                "data": labels,
                "name": str(x),
                "axisLabel": {"rotate": 45},
            },
            "yAxis": {"type": "value", "name": "频数"},
            "series": [{"name": "频数", "type": "bar", "data": counts_list}],
        }
        preview = [
            {"x": labels[i], "y": counts_list[i]} for i in range(min(len(labels), 10))
        ]
        return {"ok": True, "fig": fig, "option": option, "preview": preview}

    def _build_box(self, df, x, y, title):
        if not y:
            return {"ok": False, "error": "box 图需要提供 y 参数"}
        try:
            yv = pd.to_numeric(df[y], errors="coerce")
        except Exception as e:
            return {"ok": False, "error": f"box 图 y 必须为数值列: {e}"}

        work = df.copy()
        work["__box_y__"] = yv

        if x and x in work.columns:
            work = work.dropna(subset=["__box_y__", x])
            groups = []
            labels = []
            for val, g in work.groupby(x):
                v = g["__box_y__"].dropna().astype(float).tolist()
                if v:
                    groups.append(v)
                    labels.append(str(val))
            if not groups:
                return {"ok": False, "error": "分组后无有效数值"}
        else:
            v = work["__box_y__"].dropna().astype(float).tolist()
            if not v:
                return {"ok": False, "error": "y 列无有效数值"}
            groups = [v]
            labels = [str(y)]

        # matplotlib
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.boxplot(groups, labels=labels)
        ax.set_title(title)
        ax.set_ylabel(str(y))
        if x:
            ax.set_xlabel(str(x))
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")

        # ECharts: 计算统计量
        stats = []
        for v in groups:
            s = sorted(v)
            arr = np.array(s, dtype=float)
            q1 = float(np.percentile(arr, 25))
            q2 = float(np.percentile(arr, 50))
            q3 = float(np.percentile(arr, 75))
            iqr = q3 - q1
            low = float(max(arr[0], q1 - 1.5 * iqr))
            high = float(min(arr[-1], q3 + 1.5 * iqr))
            stats.append([low, q1, q2, q3, high])

        option = {
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "item"},
            "xAxis": {"type": "category", "data": labels, "name": str(x) if x else ""},
            "yAxis": {"type": "value", "name": str(y)},
            "series": [{"name": str(y), "type": "boxplot", "data": stats}],
        }
        preview = []
        for i in range(min(len(labels), 10)):
            preview.append({"x": labels[i], "y": stats[i][2]})  # 中位数
        return {"ok": True, "fig": fig, "option": option, "preview": preview}