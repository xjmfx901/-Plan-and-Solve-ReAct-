"""生成示例销售数据 data/sample_sales.csv（始终输出到项目根目录的 data/ 下）。"""
from __future__ import annotations

import os
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

random.seed(2024)
np.random.seed(2024)

REGIONS = ["华东", "华北", "华南", "西部"]
REGION_WEIGHTS = [0.40, 0.25, 0.22, 0.13]
REGION_SALES_FACTOR = {"华东": 1.30, "华北": 1.05, "华南": 1.15, "西部": 0.75}

CATEGORIES = ["电子产品", "服装", "食品", "家居"]
CATEGORY_SALES_FACTOR = {"电子产品": 1.40, "服装": 1.00, "食品": 0.80, "家居": 1.20}
CATEGORY_PROFIT_RATIO = {"电子产品": 0.22, "服装": 0.15, "食品": 0.08, "家居": 0.18}

# 项目根目录：scripts/make_sample_data.py -> 上两级就是项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "sample_sales.csv"


def make_sample_data(output_path: str | os.PathLike | None = None, rows: int = 180):
    """生成示例数据，默认写到 <项目根目录>/data/sample_sales.csv。"""
    if output_path is None:
        target = DEFAULT_OUTPUT
    else:
        target = Path(output_path)
        # 如果传入相对路径，也以项目根目录为基准，避免随运行目录漂移
        if not target.is_absolute():
            target = PROJECT_ROOT / target

    rows = max(120, min(rows, 200))
    start = datetime(2024, 1, 1)
    end = datetime(2024, 12, 31)
    total_days = (end - start).days

    records = []
    for i in range(rows):
        # 日期均匀分布，略偏后
        day_offset = int(np.random.beta(1.2, 1.0) * total_days)
        date = start + timedelta(days=day_offset)

        region = np.random.choice(REGIONS, p=REGION_WEIGHTS)
        category = np.random.choice(CATEGORIES)

        base_qty = np.random.randint(1, 25)
        quantity = int(base_qty)
        unit_price = round(np.random.uniform(80, 500), 2)
        sales_amount = (
            quantity
            * unit_price
            * REGION_SALES_FACTOR[region]
            * CATEGORY_SALES_FACTOR[category]
        )
        profit_ratio = CATEGORY_PROFIT_RATIO[category] * np.random.uniform(0.75, 1.25)
        profit = sales_amount * profit_ratio

        customer_age = int(np.random.randint(18, 65))
        order_id = f"ORD{2024}{i+1:05d}"

        records.append(
            {
                "order_id": order_id,
                "date": date.strftime("%Y-%m-%d"),
                "region": region,
                "product_category": category,
                "sales_amount": round(float(sales_amount), 2),
                "quantity": quantity,
                "profit": round(float(profit), 2),
                "customer_age": customer_age,
            }
        )

    df = pd.DataFrame(records)

    # 注入缺失
    n = len(df)
    sales_missing_idx = np.random.choice(n, size=max(1, int(n * 0.05)), replace=False)
    df.loc[sales_missing_idx, "sales_amount"] = np.nan

    profit_missing_idx = np.random.choice(n, size=max(1, int(n * 0.03)), replace=False)
    df.loc[profit_missing_idx, "profit"] = np.nan

    age_missing_idx = np.random.choice(n, size=max(1, int(n * 0.02)), replace=False)
    df.loc[age_missing_idx, "customer_age"] = np.nan

    # 注入异常值（sales_amount = 99999）
    df.loc[df.index[0], "sales_amount"] = 99999

    # 注入重复 3 行
    dup_rows = df.iloc[[1, 5, 10]].copy()
    df = pd.concat([df, dup_rows], ignore_index=True)

    df = df.sample(frac=1, random_state=42).reset_index(drop=True)

    target.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(target, index=False, encoding="utf-8")
    print(f"已生成示例数据: {target}（{len(df)} 行 × {len(df.columns)} 列）")
    return str(target)


if __name__ == "__main__":
    make_sample_data()