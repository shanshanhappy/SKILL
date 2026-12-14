"""系列维度三源对数：数据提取 + 验证。只读，输出结构化 JSON。
所有可变项来自 config.json。"""
import re, html, json, zipfile, xml.etree.ElementTree as ET, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from common import read_sheet_grid, col_num, num_col, clean as _clean, num as _num, rnd as _rnd

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
C = CFG["series"]
BASE = CFG["base_dir"]
BRANDS = CFG["brands"]

def _p(rel):
    return rel if os.path.isabs(rel) else os.path.join(BASE, rel)

BUDGET_FILE = {b: _p(rel) for b, rel in CFG["budget_xlsx"].items()}
DASH = _p(C["dash_html"])
RECON_FILE = _p(C["recon_html"])

# 预算表 18 指标 26预算列
BUD_COLS = {
    "销售收入": "D", "毛利额": "G", "毛利率": "J", "渠道可控费用": "M",
    "事业部品牌营销费": "P", "事业部管理费": "S", "集团管理费": "V", "税金及附加": "Y",
    "总费用": "AB", "总费率": "AE", "事业部可控费用": "AH", "事业部可控费率": "AK",
    "渠道可贡献利润额": "AN", "渠道可贡献利润率": "AQ", "事业部可控利润": "AT",
    "事业部可控利润率": "AW", "利润总额": "AZ", "利润率": "BC",
}
RATE_KEYS = {"毛利率", "总费率", "事业部可控费率", "渠道可贡献利润率", "事业部可控利润率", "利润率"}
# 汇报版明细表指标 -> (预算表键, 核对中心键, 是否率)
DASH_METRIC = {
    "毛利额（万元）": ("毛利额", "毛利额", False),
    "渠道可控利润（万元）": ("渠道可贡献利润额", "渠道可贡献利润额", False),
    "事业部可贡献利润（万元）": ("事业部可控利润", "事业部可贡献利润额", False),
    "利润总额（万元）": ("利润总额", "利润总额", False),
}
# 率指标从同一个明细表按位置取
DASH_RATE_METRIC = {
    "毛利额（万元）": ("毛利率", "毛利率"),
    "渠道可控利润（万元）": ("渠道可贡献利润率", "渠道可贡献利润率"),
    "事业部可贡献利润（万元）": ("事业部可控利润率", "事业部可贡献利润率"),
    "利润总额（万元）": ("利润率", "利润率"),
}
SERIES_ALIAS = {"品牌整体": "品牌合计", "未分系列": "空系列"}
BRAND_SEG = C["dash_states"]


def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def tables(s):
    starts = [m.start() for m in re.finditer(r"(?is)<table\b", s)]
    return [s[a:b] for a, b in zip(starts, starts[1:] + [len(s)])]


def rows_of(t):
    out = []
    for r in re.split(r"(?=<tr\b)", t)[1:]:
        cells = [clean(c) for c in re.split(r"(?=<(?:th|td)\b)", r)[1:]]
        cells = [c for c in cells if c != ""]
        if cells:
            out.append(cells)
    return out


def num(x):
    if x is None or x in ("", "—", "-"):
        return None
    x = x.replace(",", "").replace("%", "").replace("+", "")
    try:
        return float(x)
    except:
        return None


def rnd(v, rate):
    """页面显示值：金额整数万元，率1位小数百分比"""
    if v is None:
        return None
    return round(v * 100, 1) if rate else round(v)


# ---------- 1. 预算表 ----------
def load_budget(p):
    sheet_name = CFG["source_desc"].get("budget_tab_series", "").split("「")[1].split("」")[0] \
        if "「" in CFG["source_desc"].get("budget_tab_series", "") else "损益表-BY产品列"
    g, maxr, _ = read_sheet_grid(p, sheet_name)
    out = {}
    maxr = max(k[0] for k in g)
    for r in range(5, maxr + 1):
        a = g.get((r, "A"))
        b = g.get((r, "B"))
        if not a or b:  # 只取品牌合计行 + 系列小计行(B空)
            continue
        d = {}
        for label, col in BUD_COLS.items():
            raw = g.get((r, col))
            d[label] = rnd(num(raw), label in RATE_KEYS)
        out[a] = d
    return out


BUDGET = {b: load_budget(BUDGET_FILE[b]) for b in BRANDS}

# ---------- 2. 核对中心 ----------
RECON = {}
_series_map = {}
for t in tables(open(RECON_FILE, encoding="utf-8", errors="ignore").read()):
    rr = rows_of(t)
    brand = rr[0][1].replace("合计", "")
    series = [x.replace("▸", "").replace("▾", "").strip() for x in rr[0][1:]]
    _series_map[brand] = series
    d = {}
    for r in rr[2:]:
        lab = r[0].replace("▾", "").replace("▸", "").strip()
        d[lab] = {se: num(v) for se, v in zip(series, r[1:])}
    RECON[brand] = d

# ---------- 3. 汇报版明细 + KPI ----------
d = open(DASH, encoding="utf-8", errors="ignore").read()
marks = list(re.finditer(r"状态\s*(\d+)：([^<]{0,40})", d))
DASH_DATA = {}
KPI = {}
for brand, i in BRAND_SEG.items():
    seg = d[marks[i].start():marks[i + 1].start()]
    bd = {}
    for t in tables(seg):
        rr = rows_of(t)
        if not (rr and rr[0][0] == "系列" and "万元" in rr[0][1]):
            continue
        mkey = rr[0][1]
        if mkey not in DASH_METRIC:
            continue
        bud_key, rec_key, _ = DASH_METRIC[mkey]
        rbud_key, rrec_key = DASH_RATE_METRIC[mkey]
        for r in rr[2:]:
            se = SERIES_ALIAS.get(r[0], r[0])
            bd.setdefault(se, {})[bud_key] = {"b": num(r[4]), "a": num(r[2])}     # 金额 预算/实际
            bd[se][rbud_key] = {"b": num(r[9]), "a": num(r[7])}                   # 率 预算/实际
    DASH_DATA[brand] = bd
    # KPI 卡片（品牌整体层，仅实际）
    ki = seg.find("hier-kpi-grid")
    cards = {}
    kseg = seg[ki:ki + 3200]
    for m in re.finditer(r"<span>([^<]+)</span>.*?<strong>([-\d,\.]+)", kseg, re.S):
        name = clean(m.group(1))
        val = num(m.group(2))
        if name and val is not None:
            cards.setdefault(name, val)
    KPI[brand] = cards
    # 率型 KPI（费用率/总费用率/利润率）
    for m in re.finditer(r"<span>(费用率|总费用率|利润率)</span>.*?<strong>([-\d,\.]+)%", kseg, re.S):
        KPI[brand][clean(m.group(1)) + "_rate"] = num(m.group(2))

# KPI 名称 -> (预算表键, 核对中心键, rate)
KPI_MAP = {
    "销售收入": ("销售收入", "销售收入", False),
    "毛利额": ("毛利额", "毛利额", False),
    "毛利率": ("毛利率", "毛利率", True),
    "利润额": ("利润总额", "利润总额", False),
    "利润率": ("利润率", "利润率", True),
    "渠道可控费用": ("渠道可控费用", "渠道可控费用", False),
    "事业部品牌营销费": ("事业部品牌营销费", "事业部品牌营销", False),
    "事业部管理费": ("事业部管理费", "事业部管理费", False),
    "集团管理费": ("集团管理费", "集团管理费", False),
}


def judge(x, y, rate):
    if x is None or y is None:
        return "na"
    return "same" if abs(x - y) <= (0.1 if rate else 0.5) else "diff"


# ---------- 验证 ----------
print("=== 预算表系列 ===")
for b in BRANDS:
    print(b, list(BUDGET[b].keys()))
print("=== 核对中心系列 ===")
for b in BRANDS:
    print(b, _series_map[b])
print("=== 汇报版系列 ===")
for b in BRANDS:
    print(b, list(DASH_DATA[b].keys()))

print("\n=== 预算对数：预算表26预算 vs 汇报版26预算 ===")
cnt = {"same": 0, "diff": 0, "na": 0}
diffs = []
for b in BRANDS:
    for se, metrics in DASH_DATA[b].items():
        if se not in BUDGET[b]:
            print(f"  预算表无系列 {b}/{se}")
            continue
        for k, pair in metrics.items():
            bv = BUDGET[b][se].get(k)
            dv = pair["b"]
            st = judge(bv, dv, k in RATE_KEYS or k.endswith("利润率") or k == "毛利率")
            cnt[st] += 1
            if st == "diff":
                diffs.append((b, se, k, bv, dv))
print("预算对数统计", cnt)
for x in diffs[:30]:
    print("  DIFF", x)

print("\n=== 实际对数：核对中心 vs 汇报版 ===")
cnt2 = {"same": 0, "diff": 0, "na": 0}
diffs2 = []
for b in BRANDS:
    for se, metrics in DASH_DATA[b].items():
        col = se if se != "品牌合计" else b + "合计"
        for k, pair in metrics.items():
            rec_k = DASH_METRIC.get(k) or next((v[1] for vv, v in DASH_METRIC.items() if vv == k), None)
            # 反查核对中心键
            rk = None
            for mk, (bk, rkey, _) in DASH_METRIC.items():
                rate_keys = DASH_RATE_METRIC[mk]
                if k == bk or k == rate_keys[0]:
                    rk = rkey if k == bk else rate_keys[1]
                    break
            if rk is None or col not in _series_map[b]:
                cnt2["na"] += 1
                continue
            rv = RECON[b].get(rk, {}).get(col)
            dv = pair["a"]
            st = judge(rv, dv, k in RATE_KEYS or k.endswith("利润率") or k == "毛利率")
            cnt2[st] += 1
            if st == "diff":
                diffs2.append((b, se, k, rv, dv))
print("实际对数统计", cnt2)
for x in diffs2[:30]:
    print("  DIFF", x)

# 保存
data = {"BUDGET": BUDGET, "RECON": RECON, "DASH": DASH_DATA, "KPI": KPI,
        "SERIES": {b: _series_map[b] for b in BRANDS}}
_out = os.path.join(ROOT, "series_data.json")
with open(_out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=1)
print("\nSAVED", _out)
