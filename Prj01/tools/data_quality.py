"""data_quality 工具：数据质量诊断（缺失、重复、异常、常量列、类型问题）。"""
from __future__ import annotations

import pandas as pd

from .base import BaseTool, fail, ok, read_dataframe, safe_float, safe_int


class DataQualityTool(BaseTool):
    name = "data_quality"
    description = (
        "对数据做质量诊断，返回缺失统计（按列）、重复行数量与样例索引、"
        "IQR 异常值统计、常量列、疑似类型问题（object 列可转数值比例高）。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "数据文件路径"},
            "columns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "要检查的列（可选，默认全部）",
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
            return fail("数据为空，无法做质量诊断")

        target_cols = params.get("columns") or list(df.columns)
        target_cols = [c for c in target_cols if c in df.columns]

        # 1. 缺失统计
        missing = {}
        for col in target_cols:
            cnt = int(df[col].isna().sum())
            if cnt > 0:
                missing[str(col)] = {
                    "count": cnt,
                    "ratio": round(cnt / max(len(df), 1), 4),
                }

        # 2. 重复行
        try:
            dup_mask = df.duplicated()
            dup_count = int(dup_mask.sum())
            dup_indices = df.index[dup_mask].tolist()[:5]
        except Exception:
            dup_count = 0
            dup_indices = []
        duplicates = {"count": dup_count, "sample_indices": [int(i) for i in dup_indices]}

        # 3. 异常值 IQR
        outliers = {}
        for col in target_cols:
            s = df[col]
            if not pd.api.types.is_numeric_dtype(s):
                continue
            vals = s.dropna()
            if len(vals) < 5:
                continue
            try:
                q1 = vals.quantile(0.25)
                q3 = vals.quantile(0.75)
                iqr = q3 - q1
                if iqr == 0:
                    continue
                lower = q1 - 1.5 * iqr
                upper = q3 + 1.5 * iqr
                mask = (vals < lower) | (vals > upper)
                cnt = int(mask.sum())
                if cnt > 0:
                    outliers[str(col)] = {
                        "count": cnt,
                        "method": "IQR",
                        "lower": safe_float(lower, 2),
                        "upper": safe_float(upper, 2),
                    }
            except Exception:
                continue

        # 4. 常量列
        constant_columns = []
        for col in target_cols:
            try:
                if int(df[col].nunique(dropna=True)) <= 1:
                    constant_columns.append(str(col))
            except Exception:
                pass

        # 5. 类型问题
        type_issues = []
        for col in target_cols:
            s = df[col]
            if s.dtype != "object":
                continue
            non_null = s.dropna()
            if len(non_null) == 0:
                continue
            try:
                converted = pd.to_numeric(non_null, errors="coerce")
                ratio = float(converted.notna().sum()) / len(non_null)
                if ratio > 0.5:
                    type_issues.append(
                        {
                            "column": str(col),
                            "issue": f"object 列中 {int(ratio * 100)}% 可转数值",
                        }
                    )
            except Exception:
                continue

        summary = (
            f"共 {int(df.shape[0])} 行 {int(df.shape[1])} 列，"
            f"缺失 {sum(v['count'] for v in missing.values())} 个，"
            f"重复 {dup_count} 行，"
            f"异常 {sum(v['count'] for v in outliers.values())} 个"
        )

        data = {
            "missing": missing,
            "duplicates": duplicates,
            "outliers": outliers,
            "constant_columns": constant_columns,
            "type_issues": type_issues,
            "summary": summary,
        }
        return ok(data)