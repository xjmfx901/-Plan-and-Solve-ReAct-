"""data_statistics 工具：描述性统计与类别频次。"""
from __future__ import annotations

import pandas as pd

from .base import (
    BaseTool,
    detect_datetime_columns,
    fail,
    ok,
    read_dataframe,
    safe_float,
    safe_int,
)


class DataStatisticsTool(BaseTool):
    name = "data_statistics"
    description = (
        "计算数值列的描述性统计（count/mean/std/min/q1/median/q3/max）、"
        "类别列 Top 值频次、日期列的最小/最大时间。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "数据文件路径"},
            "columns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "要统计的列（可选，默认全部）",
            },
        },
        "required": ["file_path"],
    }

    def run(self, params: dict) -> dict:
        file_path = params.get("file_path")
        try:
            df = read_dataframe(file_path)
        except FileNotFoundError as e:
            return fail(str(e))
        except Exception as e:
            return fail(f"读取失败: {e}")

        if df is None or df.shape[0] == 0:
            return fail("数据为空，无法统计")

        target_cols = params.get("columns") or list(df.columns)
        target_cols = [c for c in target_cols if c in df.columns]
        datetime_cols = set(detect_datetime_columns(df))

        numeric_stats: dict = {}
        categorical_stats: dict = {}
        datetime_stats: dict = {}

        for col in target_cols:
            s = df[col]
            col_name = str(col)
            if col_name in datetime_cols:
                try:
                    dt = pd.to_datetime(s, errors="coerce").dropna()
                    if len(dt) > 0:
                        datetime_stats[col_name] = {
                            "min": dt.min().isoformat(),
                            "max": dt.max().isoformat(),
                        }
                except Exception:
                    pass
                continue

            if pd.api.types.is_numeric_dtype(s):
                vals = s.dropna()
                if len(vals) > 0:
                    numeric_stats[col_name] = {
                        "count": safe_int(len(vals)),
                        "mean": safe_float(vals.mean(), 3),
                        "std": safe_float(vals.std(), 3),
                        "min": safe_float(vals.min(), 3),
                        "q1": safe_float(vals.quantile(0.25), 3),
                        "median": safe_float(vals.median(), 3),
                        "q3": safe_float(vals.quantile(0.75), 3),
                        "max": safe_float(vals.max(), 3),
                    }
            else:
                try:
                    vc = s.value_counts(dropna=True)
                    total = int(vc.sum())
                    top_vals = []
                    for idx, cnt in vc.head(10).items():
                        top_vals.append(
                            {
                                "value": str(idx),
                                "count": int(cnt),
                                "ratio": round(int(cnt) / max(total, 1), 4),
                            }
                        )
                    categorical_stats[col_name] = {
                        "unique": safe_int(s.nunique(dropna=True)),
                        "top_values": top_vals,
                    }
                except Exception:
                    continue

        data = {
            "numeric": numeric_stats,
            "categorical": categorical_stats,
            "datetime": datetime_stats,
        }
        return ok(data)