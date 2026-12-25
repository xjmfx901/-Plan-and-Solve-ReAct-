"""correlation_analysis 工具：数值列相关性分析。"""
from __future__ import annotations

import pandas as pd

from .base import BaseTool, fail, ok, read_dataframe, safe_float


class CorrelationAnalysisTool(BaseTool):
    name = "correlation_analysis"
    description = (
        "计算数值列之间的相关性矩阵（pearson 或 spearman），"
        "并输出 |corr| >= threshold 的强相关对。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "数据文件路径"},
            "columns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "参与计算的数值列（可选，默认全部数值列）",
            },
            "method": {"type": "string", "description": "pearson 或 spearman（默认 pearson）"},
            "threshold": {"type": "number", "description": "强相关阈值（默认 0.3）"},
        },
        "required": ["file_path"],
    }

    def run(self, params: dict) -> dict:
        file_path = params.get("file_path")
        method = (params.get("method") or "pearson").lower()
        threshold = params.get("threshold", 0.3)
        try:
            threshold = float(threshold)
        except Exception:
            threshold = 0.3

        try:
            df = read_dataframe(file_path)
        except FileNotFoundError as e:
            return fail(str(e))
        except Exception as e:
            return fail(f"读取失败: {e}")

        if df is None or df.shape[0] == 0:
            return fail("数据为空，无法计算相关性")

        cols = params.get("columns")
        if cols:
            cols = [c for c in cols if c in df.columns]
            numeric_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        else:
            numeric_cols = df.select_dtypes(include="number").columns.tolist()

        if len(numeric_cols) < 2:
            return fail(
                f"数值列不足 2 个（当前 {len(numeric_cols)} 个: {numeric_cols}），无法计算相关性"
            )

        sub = df[numeric_cols].apply(pd.to_numeric, errors="coerce")
        try:
            if method == "spearman":
                corr = sub.corr(method="spearman", numeric_only=True)
            else:
                corr = sub.corr(method="pearson", numeric_only=True)
        except Exception as e:
            return fail(f"相关性计算失败: {e}")

        matrix: dict = {}
        for c1 in numeric_cols:
            matrix[str(c1)] = {}
            for c2 in numeric_cols:
                try:
                    v = corr.loc[c1, c2]
                    matrix[str(c1)][str(c2)] = safe_float(v, 3)
                except Exception:
                    matrix[str(c1)][str(c2)] = None

        strong_pairs = []
        n = len(numeric_cols)
        for i in range(n):
            for j in range(i + 1, n):
                c1 = numeric_cols[i]
                c2 = numeric_cols[j]
                try:
                    v = corr.loc[c1, c2]
                except Exception:
                    continue
                if v is None:
                    continue
                try:
                    if pd.isna(v):
                        continue
                    fv = float(v)
                except Exception:
                    continue
                if abs(fv) >= threshold:
                    direction = "正" if fv > 0 else "负"
                    strength = "强" if abs(fv) >= 0.7 else ("中等" if abs(fv) >= 0.4 else "弱")
                    strong_pairs.append(
                        {
                            "x": str(c1),
                            "y": str(c2),
                            "corr": round(fv, 3),
                            "direction": f"{direction}{strength}相关",
                        }
                    )

        if strong_pairs:
            parts = [f"{p['x']} 与 {p['y']} {p['direction']}({p['corr']})" for p in strong_pairs[:5]]
            summary = "；".join(parts)
        else:
            summary = f"未发现 |corr| >= {threshold} 的强相关对"

        data = {
            "matrix": matrix,
            "strong_pairs": strong_pairs,
            "summary": summary,
        }
        return ok(data)