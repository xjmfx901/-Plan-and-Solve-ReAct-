"""data_cleaner 工具：清洗数据并保存为新文件。"""
from __future__ import annotations

import os

import pandas as pd

from .base import BaseTool, fail, ok, read_dataframe


class DataCleanerTool(BaseTool):
    name = "data_cleaner"
    description = (
        "清洗数据：删除重复行、按策略处理缺失值、删除指定列、类型转换、"
        "IQR 异常值截断或删除，并将结果保存为 CSV。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "输入文件路径"},
            "output_path": {"type": "string", "description": "输出文件路径（默认 outputs/cleaned_data.csv）"},
            "drop_duplicates": {"type": "boolean", "description": "是否删除重复行（默认 true）"},
            "missing_strategy": {
                "type": "string",
                "description": "缺失处理策略: auto|drop|fill",
            },
            "fill_value": {"description": "全局填充值（fill 策略下使用，可选）"},
            "columns_to_drop": {
                "type": "array",
                "items": {"type": "string"},
                "description": "要删除的列（可选）",
            },
            "type_conversions": {
                "type": "object",
                "description": "类型转换映射，例如 {\"customer_age\":\"float\"}",
            },
            "outlier_strategy": {
                "type": "string",
                "description": "异常值处理: none|clip|drop",
            },
            "outlier_columns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "异常值处理的列（可选，默认所有数值列）",
            },
        },
        "required": ["file_path"],
    }

    def run(self, params: dict) -> dict:
        file_path = params.get("file_path")
        output_path = params.get("output_path") or "outputs/cleaned_data.csv"
        drop_duplicates = bool(params.get("drop_duplicates", True))
        missing_strategy = (params.get("missing_strategy") or "auto").lower()
        fill_value = params.get("fill_value", None)
        columns_to_drop = params.get("columns_to_drop") or []
        type_conversions = params.get("type_conversions") or {}
        outlier_strategy = (params.get("outlier_strategy") or "none").lower()
        outlier_columns = params.get("outlier_columns") or None

        try:
            df = read_dataframe(file_path)
        except FileNotFoundError as e:
            return fail(str(e))
        except Exception as e:
            return fail(f"读取失败: {e}")

        if df is None or df.shape[0] == 0:
            return fail("数据为空，无法清洗")

        rows_before, cols_before = int(df.shape[0]), int(df.shape[1])
        actions: list[str] = []
        df = df.copy()

        # 1. 删除列
        for col in columns_to_drop:
            if col in df.columns:
                df = df.drop(columns=[col])
                actions.append(f"删除列 {col}")

        # 2. 缺失处理
        if missing_strategy == "auto":
            cols_high_missing = []
            for col in list(df.columns):
                try:
                    ratio = float(df[col].isna().mean())
                except Exception:
                    continue
                if ratio > 0.5:
                    cols_high_missing.append(col)
                    actions.append(f"{col} 缺失比例 {ratio:.1%}，删除该列")
                    continue
                if ratio == 0:
                    continue
                miss_cnt = int(df[col].isna().sum())
                if pd.api.types.is_numeric_dtype(df[col]):
                    med = df[col].median()
                    if pd.notna(med):
                        df[col] = df[col].fillna(med)
                        actions.append(f"{col} 缺失 {miss_cnt} 个用中位数 {med:.2f} 填充")
                elif pd.api.types.is_datetime64_any_dtype(df[col]):
                    df[col] = df[col].ffill().bfill()
                    actions.append(f"{col} 缺失 {miss_cnt} 个用前向/后向填充")
                else:
                    mode_vals = df[col].mode()
                    if len(mode_vals) > 0:
                        df[col] = df[col].fillna(mode_vals.iloc[0])
                        actions.append(
                            f"{col} 缺失 {miss_cnt} 个用众数 {mode_vals.iloc[0]} 填充"
                        )
                    else:
                        actions.append(f"{col} 缺失 {miss_cnt} 个无法推断众数")
            if cols_high_missing:
                df = df.drop(columns=cols_high_missing)
        elif missing_strategy == "drop":
            before = len(df)
            df = df.dropna()
            actions.append(f"删除含缺失的行 {before - len(df)} 行")
        elif missing_strategy == "fill":
            fv = fill_value if fill_value is not None else "未知"
            df = df.fillna(fv)
            actions.append(f"缺失值统一填充为 {fv}")
        else:
            actions.append(f"未知缺失策略 {missing_strategy}，跳过")

        # 3. 类型转换
        for col, target in type_conversions.items():
            if col not in df.columns:
                continue
            try:
                t = str(target).lower()
                if t in ("float", "float64"):
                    df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
                elif t in ("int", "int64"):
                    df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
                elif t in ("datetime", "date"):
                    df[col] = pd.to_datetime(df[col], errors="coerce")
                elif t in ("str", "string", "object"):
                    df[col] = df[col].astype(str)
                else:
                    df[col] = df[col].astype(target)
                actions.append(f"{col} 类型转换为 {target}")
            except Exception as e:
                actions.append(f"{col} 类型转换失败: {e}")

        # 4. 重复行
        if drop_duplicates:
            before = len(df)
            df = df.drop_duplicates()
            removed = before - len(df)
            if removed > 0:
                actions.append(f"删除重复行 {removed} 行")

        # 5. 异常值处理
        if outlier_strategy in ("clip", "drop"):
            target_cols = outlier_columns or [
                c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])
            ]
            for col in list(target_cols):
                if col not in df.columns or not pd.api.types.is_numeric_dtype(df[col]):
                    continue
                vals = df[col].dropna()
                if len(vals) < 5:
                    continue
                q1 = vals.quantile(0.25)
                q3 = vals.quantile(0.75)
                iqr = q3 - q1
                if iqr == 0:
                    continue
                lower = q1 - 1.5 * iqr
                upper = q3 + 1.5 * iqr
                mask = (df[col] < lower) | (df[col] > upper)
                cnt = int(mask.sum())
                if cnt == 0:
                    continue
                if outlier_strategy == "clip":
                    df[col] = df[col].clip(lower=lower, upper=upper)
                    actions.append(f"{col} 异常值截断到 [{lower:.2f}, {upper:.2f}]（{cnt} 个）")
                elif outlier_strategy == "drop":
                    df = df.loc[~mask].reset_index(drop=True)
                    actions.append(f"{col} 异常值删除 {cnt} 行")

        # 保存
        try:
            out_dir = os.path.dirname(output_path)
            if out_dir and not os.path.exists(out_dir):
                os.makedirs(out_dir, exist_ok=True)
            df.to_csv(output_path, index=False, encoding="utf-8")
        except Exception as e:
            return fail(f"保存清洗文件失败: {e}")

        # 剩余缺失
        remaining = {}
        for col in df.columns:
            cnt = int(df[col].isna().sum())
            if cnt > 0:
                remaining[str(col)] = cnt

        # 返回相对路径（如果输出在项目根目录下）
        cleaned_path_return = output_path
        if os.path.isabs(output_path):
            try:
                rel = os.path.relpath(output_path)
                if not rel.startswith(".."):
                    cleaned_path_return = rel
            except Exception:
                pass

        data = {
            "cleaned_path": cleaned_path_return,
            "rows_before": rows_before,
            "rows_after": int(df.shape[0]),
            "columns_before": cols_before,
            "columns_after": int(df.shape[1]),
            "actions": actions,
            "remaining_missing": remaining,
        }
        return ok(data)