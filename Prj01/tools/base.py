"""统一工具基类与通用辅助函数。"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd


class BaseTool:
    """所有工具的基类。子类需定义 name / description / parameters 并实现 run。"""

    name: str = ""
    description: str = ""
    parameters: dict = {}

    def run(self, params: dict) -> dict:
        """返回统一结构: {"success": bool, "data": dict, "error": str|None}"""
        raise NotImplementedError


def ok(data: dict) -> dict:
    return {"success": True, "data": data, "error": None}


def fail(error: str) -> dict:
    return {"success": False, "data": {}, "error": error}


def to_jsonable(v: Any):
    """将任意值转为可 JSON 序列化的原生类型。"""
    if v is None:
        return None
    try:
        if isinstance(v, (pd.Timestamp, datetime)):
            return v.isoformat()
        if isinstance(v, (int, float, str, bool)):
            return v
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            fv = float(v)
            return None if np.isnan(fv) else fv
        if isinstance(v, (np.bool_,)):
            return bool(v)
        if isinstance(v, np.ndarray):
            return [to_jsonable(x) for x in v.tolist()]
        if isinstance(v, list):
            return [to_jsonable(x) for x in v]
        if isinstance(v, dict):
            return {str(k): to_jsonable(val) for k, val in v.items()}
        # pd.NA / NaN 处理
        if pd.isna(v):
            return None
    except Exception:
        pass
    try:
        s = str(v)
        return s
    except Exception:
        return None


def read_dataframe(file_path: str, sheet_name=None, encoding: str | None = None) -> pd.DataFrame:
    """通用读取 DataFrame：支持 CSV / Excel，自动尝试多种编码。"""
    if not file_path or not isinstance(file_path, str):
        raise FileNotFoundError("file_path 为空")
    import os
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".xlsx", ".xls"):
        sn = sheet_name if sheet_name not in (None, "") else 0
        try:
            sn = int(sn)
        except (ValueError, TypeError):
            pass
        return pd.read_excel(file_path, sheet_name=sn)

    encodings = []
    if encoding:
        encodings.append(encoding)
    encodings.extend(["utf-8", "utf-8-sig", "gbk", "gb18030", "latin-1"])

    last_err: Exception | None = None
    for enc in encodings:
        try:
            return pd.read_csv(file_path, encoding=enc)
        except UnicodeDecodeError as e:
            last_err = e
            continue
        except Exception as e:
            last_err = e
            break
    # 最后兜底
    try:
        return pd.read_csv(file_path, encoding="utf-8", errors="replace")
    except Exception as e:
        raise RuntimeError(f"读取失败: {last_err or e}")


def detect_datetime_columns(df: pd.DataFrame) -> list[str]:
    """识别日期列：列名含 date/time 或可转换 datetime 比例高。"""
    date_cols: list[str] = []
    for col in df.columns:
        col_name = str(col)
        series = df[col]
        if pd.api.types.is_datetime64_any_dtype(series):
            date_cols.append(col_name)
            continue
        # 只看 object / string 列
        if series.dtype != "object" and not str(series.dtype).startswith("string"):
            continue
        non_null = series.dropna()
        if len(non_null) == 0:
            continue
        name_lower = col_name.lower()
        try:
            sample = non_null.head(30)
            converted = pd.to_datetime(sample, errors="coerce")
            ratio = converted.notna().sum() / max(len(sample), 1)
        except Exception:
            continue
        if "date" in name_lower or "time" in name_lower:
            if ratio >= 0.5:
                date_cols.append(col_name)
        else:
            if ratio >= 0.9:
                date_cols.append(col_name)
    return date_cols


def safe_float(v, digits: int = 2):
    """安全将值转为浮点数，NaN 转 None。"""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
        return round(float(v), digits)
    except Exception:
        return None


def safe_int(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
        return int(v)
    except Exception:
        return None


def json_dumps(obj) -> str:
    """统一 JSON 序列化。"""
    try:
        return json.dumps(obj, ensure_ascii=False, default=to_jsonable)
    except Exception:
        return json.dumps({"success": False, "error": "序列化失败"}, ensure_ascii=False)