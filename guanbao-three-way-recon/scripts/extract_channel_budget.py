# -*- coding: utf-8 -*-
"""渠道维度：从三份 xlsx 的「损益表-BY渠道BY月」直接提取 26年预算 显示值。
输出与既有 budget.json 同构：{brand: {channel: {科目: 值}}}。纯标准库。"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_sheet_grid, col_num, num_col, num, rnd, clean

SHEET_NAME = "损益表-BY渠道BY月"

# 预算表行标签 -> 报告键名（HTML 口径）。别名只改这两处；其余同名。
LABEL_TO_KEY = {
    "事业部品牌营销费": "事业部品牌营销",
    "推广费率小计": "推广费小计费率",
}
# 目标键名同 budget.json 的 66 项（按报告口径）。用于过滤掉预算表独有的科目。
TARGET_KEYS = [
    "GMV", "退后GMV", "销售收入", "销售成本", "产品成本小计", "正装成本", "赠品成本", "物流成本",
    "毛利额", "毛利率", "产品毛利率", "物流费率", "渠道可控费用", "站内推广费",
    "站内推广费-效果类工具", "站内推广费-非效果类工具", "站外投放（归集站内）", "直播推广费",
    "直播费用-坑位费", "直播费用-达人投流费", "直播费用-短直", "达人佣金费", "平台扣点费",
    "渠道人力费用", "渠道运营费", "渠道可贡献利润额", "渠道可贡献利润率", "事业部品牌营销",
    "站外推广费", "品牌公关费", "品牌宣传费", "事业部管理费", "人力费用", "房租水电", "产品费用",
    "报废整改", "其他运营费", "折旧费用", "事业部可贡献利润额", "事业部可贡献利润率",
    "集团管理费", "税金及附加", "总费用率", "渠道可控费率", "推广费小计费率", "站内推广费率",
    "直播推广费率", "达人佣金费率", "平台扣点费率", "渠道人力费率", "渠道运营费率",
    "事业部品牌营销费率", "站外推广费率", "品牌公关费率", "品牌宣传费率", "事业部管理费率",
    "人力费率", "房租水电费率", "产品费率", "报废整改率", "其他运营费率", "折旧费率",
    "集团管理费率", "税金及附加费率", "利润总额", "利润率",
]


def is_rate_key(k):
    return "率" in k


def extract_one(xlsx_path, brand):
    grid, maxrow, maxcol = read_sheet_grid(xlsx_path, SHEET_NAME)

    # 第4行=级别，第5行=渠道名。三级渠道块的起始列；品牌合计在 B 列。
    level_row, name_row, sub_row = 4, 5, 6
    # 找第6行里 "26年预算" 子列的列号集合（每个块起点+1）
    def cell(r, c):
        return grid.get((r, num_col(c))) if isinstance(c, int) else grid.get((r, c))

    # 品牌合计：B 列块 -> 26预算在 C 列
    brand_total_col = 3  # C

    # 三级渠道：第4行标记 "三级渠道" 的起始列
    starts = []
    for c in range(1, maxcol + 1):
        v = cell(level_row, c)
        if v is not None and "三级渠道" in str(v):
            starts.append(c)
    channels = {"品牌合计": brand_total_col}
    for c in starts:
        name = cell(name_row, c)
        name = clean(str(name)) if name is not None else ""
        if not name:
            continue  # 忽略空白标题、全 0 的占位块
        budget_col = c + 1  # 每块3列：25实际/26预算/26同比
        channels[name] = budget_col

    # 科目行：A 列，7 起。表尾有「版本对比区」会重复同名科目，只取首次出现（数据区）。
    row_to_key = {}
    seen = set()
    for r in range(7, maxrow + 1):
        lab = cell(r, 1)
        if lab is None:
            continue
        lab = clean(str(lab))
        key = LABEL_TO_KEY.get(lab, lab)
        if key in TARGET_KEYS and key not in seen:
            seen.add(key)
            row_to_key[r] = key

    out = {}
    for ch, bcol in channels.items():
        d = {}
        for r, key in row_to_key.items():
            raw = cell(r, bcol)
            d[key] = rnd(num(raw), is_rate_key(key))
        out[ch] = d
    return out


def extract_all(config):
    base = config["base_dir"]
    brands = config["brands"]
    result = {}
    for b in brands:
        rel = config["budget_xlsx"][b]
        path = rel if os.path.isabs(rel) else os.path.join(base, rel)
        result[b] = extract_one(path, b)
    return result


if __name__ == "__main__":
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    data = extract_all(cfg)
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "budget_extracted.json")
    json.dump(data, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("SAVED", out_path)
    for b in data:
        print(b, "channels", list(data[b].keys()), "metrics", len(next(iter(data[b].values()))))
