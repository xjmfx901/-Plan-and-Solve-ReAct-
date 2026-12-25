"""data_loader 工具：读取 CSV/Excel 并返回数据概览。"""
from __future__ import annotations

import os

import pandas as pd

from .base import (
    BaseTool,
    detect_datetime_columns,
    fail,
    ok,
    read_dataframe,
    to_jsonable,
)


class DataLoaderTool(BaseTool):
    name = "data_loader"
    description = (
        "读取 CSV/Excel 数据文件，返回行数、列数、列类型、样例值、"
        "数值列/类别列/日期列清单与前 5 行样本。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "CSV 或 Excel 文件路径"},
            "sheet_name": {"type": "string", "description": "Excel sheet 名称或索引（可选）"},
            "encoding": {"type": "string", "description": "CSV 编码（可选，自动尝试）"},
        },
        "required": ["file_path"],
    }

    def run(self, params: dict) -> dict:
        file_path = params.get("file_path")
        try:
            df = read_dataframe(
                file_path,
                sheet_name=params.get("sheet_name"),
                encoding=params.get("encoding"),
            )
        except FileNotFoundError as e:
            return fail(str(e))
        except Exception as e:
            return fail(f"读取失败: {e}")

        if df is None or df.shape[0] == 0 or df.shape[1] == 0:
            return fail("数据为空（0 行或 0 列）")

        columns_info = []
        for col in df.columns:
            col_name = str(col)
            s = df[col]
            missing = int(s.isna().sum())
            try:
                unique = int(s.nunique(dropna=True))
            except Exception:
                unique = 0
            sample_vals = []
            try:
                sample_vals = [to_jsonable(v) for v in s.dropna().head(5).tolist()]
            except Exception:
                sample_vals = []
            columns_info.append(
                {
                    "name": col_name,
                    "dtype": str(s.dtype),
                    "missing_count": missing,
                    "unique_count": unique,
                    "sample_values": sample_vals,
                }
            )

        numeric_cols = [str(c) for c in df.select_dtypes(include="number").columns.tolist()]
        datetime_cols = detect_datetime_columns(df)
        cat_cols = [
            str(c)
            for c in df.columns
            if str(c) not in numeric_cols and str(c) not in datetime_cols
        ]

        head_records = []
        try:
            head_df = df.head(5)
            for _, row in head_df.iterrows():
                rec = {}
                for col in df.columns:
                    rec[str(col)] = to_jsonable(row[col])
                head_records.append(rec)
        except Exception:
            head_records = []

        data = {
            "file_path": file_path,
            "shape": {"rows": int(df.shape[0]), "cols": int(df.shape[1])},
            "columns": columns_info,
            "numeric_columns": numeric_cols,
            "categorical_columns": cat_cols,
            "datetime_columns": datetime_cols,
            "head": head_records,
        }
        return ok(data)