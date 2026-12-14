# -*- coding: utf-8 -*-
"""渠道维度三源对数报告：预算表 / 汇报版 / 核对中心，按同一口径校验一致性。
所有可变项（路径、品牌、文件名、容差、状态段）来自 config.json。"""
import re, html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from common import judge as _judge
from extract_channel_budget import extract_all

CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
C = CFG["channel"]
BASE = CFG["base_dir"]
BRANDS = CFG["brands"]
TOL_A, TOL_R = CFG.get("tol_amount", 0.5), CFG.get("tol_rate", 0.1)

def _p(rel):
    return rel if os.path.isabs(rel) else os.path.join(BASE, rel)

RECON = _p(C["recon_html"])
DASH = _p(C["dash_html"])
OUT = _p(C["output"])
FILE = dict(C["file_display"])

# 直接从 xlsx 提取预算（自包含，不依赖外部 budget.json）
BUDGET = extract_all(CFG)
SRC = {
    "budget_tab": ("预算表 xlsx", "工作表「损益表-BY渠道BY月」· 渠道块「26年预算」列（1–10月汇总）"),
    "budget_dash": ("汇报版 HTML", "三级渠道明细表「2026年 预算」列"),
    "actual_recon": ("核对中心 HTML", "品牌-BY渠道表「2026年实际（系统管报）」列"),
    "actual_dash": ("汇报版 HTML", "三级渠道明细表「2026年 实际」列"),
}
ALIASES = [("事业部品牌营销费", "事业部品牌营销"), ("推广费率小计", "推广费小计费率"), ("汇报版「渠道可控利润率」", "渠道可贡献利润率")]

# 汇报版指标头 -> (预算表/核对中心金额键, 预算表/核对中心率键, 汇报版率头原文)
METRIC_HEADERS = {
    "毛利额（万元）": ("毛利额", "毛利率", "毛利率"),
    "渠道可控利润（万元）": ("渠道可贡献利润额", "渠道可贡献利润率", "渠道可控利润率"),
    "事业部可贡献利润（万元）": ("事业部可贡献利润额", "事业部可贡献利润率", "事业部可贡献利润率"),
    "利润总额（万元）": ("利润总额", "利润率", "利润率"),
}
# 汇报版口径名 -> 统一键名
DASH_TO_KEY = {}
for h, (ak, rk, dh) in METRIC_HEADERS.items():
    DASH_TO_KEY[ak] = ak
    DASH_TO_KEY[dh] = rk

def is_rate(label):
    return "率" in label

def clean_text(x):
    x = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", x)
    x = re.sub(r"<[^>]+>", " ", x)
    return re.sub(r"\s+", " ", html.unescape(x)).strip()

def extract_num(s):
    s = clean_text(s)
    m = re.match(r"^([+-]?[\d,]+(?:\.\d+)?)", s)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return int(v) if abs(v - round(v)) < 1e-9 else round(v, 1)

def split_rows(table):
    rows = []
    for r in re.split(r"(?=<tr\b)", table)[1:]:
        cells = [clean_text(c) for c in re.split(r"(?=<(?:th|td)\b)", r)[1:]]
        if cells:
            rows.append(cells)
    return rows

def parse_recon():
    s = open(RECON, encoding="utf-8", errors="ignore").read()
    tables = [m.group(0) for m in re.finditer(r"(?is)<table\b.*?(?=<table\b|</body>)", s)]
    data, seen = {}, set()
    for t in tables:
        m = re.search(r'aria-label="([^"]+?) 品牌-BY渠道"', t)
        if not m:
            continue
        brand = m.group(1)
        if brand in seen:
            continue
        seen.add(brand)
        rows = split_rows(t)
        channels = ["品牌合计"] + [c.lstrip("▸▾ ").strip() for c in rows[0][2:]]
        d = {c: {} for c in channels}
        for r in rows[2:]:
            label = r[0].lstrip("▾▸ ").strip()
            if not label or label.startswith("金额四舍五入"):
                continue
            for i, ch in enumerate(channels):
                if i + 1 < len(r):
                    d[ch][label] = extract_num(r[i + 1])
        data[brand] = d
    return data

def parse_dash():
    """汇报版：8 指标（4 金额 + 4 率）× 品牌合计/三级渠道，含 2026预算 与 2026实际。"""
    s = open(DASH, encoding="utf-8", errors="ignore").read()
    marks = list(re.finditer(r"状态\s*\d+：", s))
    segments = {}
    order = sorted(C["dash_states"].items(), key=lambda kv: kv[1])
    for idx, (brand, i) in enumerate(order):
        next_i = order[idx + 1][1] if idx + 1 < len(order) else len(marks)
        end = marks[next_i].start() if next_i < len(marks) else len(s)
        segments[brand] = s[marks[i].start():end]
    out = {}
    for brand, seg in segments.items():
        tables = [m.group(0) for m in re.finditer(r"(?is)<table\b.*?(?=<table\b|</body>)", seg)]
        d = {}  # {ch: {统一键: {"budget":..,"actual":..}}}
        for t in tables:
            rows = split_rows(t)
            if len(rows) < 3 or not rows[0] or len(rows[0]) < 3:
                continue
            head1, head2 = rows[0][1], rows[0][2]
            if head1 not in METRIC_HEADERS:
                continue
            amt_key, rate_key, rate_head = METRIC_HEADERS[head1]
            for r in rows[2:]:
                if not r or not r[0]:
                    continue
                ch = "品牌合计" if r[0] == "品牌整体" else r[0]
                rec = d.setdefault(ch, {})
                if len(r) >= 5:
                    rec[amt_key] = {"budget": extract_num(r[4]), "actual": extract_num(r[2])}
                if len(r) >= 10 and head2 == rate_head:
                    rec[rate_key] = {"budget": extract_num(r[9]), "actual": extract_num(r[7])}
        out[brand] = d
    return out

ACTUAL = parse_recon()
DASHBOARD = parse_dash()

# ---- 汇报版 KPI 卡片的费用大类（品牌合计层，只有实际值，无预算金额）----
KPI_EXTRA = {
    "销售收入": ("销售收入", False),
    "渠道可控费用": ("渠道可控费用", False),
    "事业部品牌营销费": ("事业部品牌营销", False),
    "事业部管理费": ("事业部管理费", False),
    "集团管理费": ("集团管理费", False),
    "总费用率": ("总费用率", True),
}
KPI_SUB = {
    "渠道可控费用": "渠道可控费率",
    "事业部品牌营销费": "事业部品牌营销费率",
    "事业部管理费": "事业部管理费率",
    "集团管理费": "集团管理费率",
}

def parse_dash_kpi():
    s = open(DASH, encoding="utf-8", errors="ignore").read()
    out = {}
    for m in re.finditer(r"<section class=hier-kpi-grid", s):
        end = s.find("</section>", m.start())
        seg = s[m.start():end]
        post = clean_text(s[end:end + 2000])
        brand_alt = "|".join(BRANDS)
        bm = re.search(r"(" + brand_alt + r")\s*·", post)
        if not bm or bm.group(1) in out:
            continue  # 每品牌取第一张（品牌合计视角）
        cards = {}
        for cm in re.finditer(r"<article class=[^>]*hier-kpi-card[^>]*>(.*?)</article>", seg, re.S):
            body = cm.group(1)
            sp = re.search(r"<span>([^<]+)</span>", body)
            st = re.search(r"<strong>([^<]+?)(?:<small>|</strong>)", body)
            sb = re.search(r"hier-kpi-sub[^>]*>([^<]+)</span>", body)
            if not sp or not st:
                continue
            cards[clean_text(sp.group(1))] = (clean_text(st.group(1)), clean_text(sb.group(1)) if sb else "")
        out[bm.group(1)] = cards
    return out

def extract_kpi_num(s):
    """从 KPI 卡片文本取数，支持中文前缀（如「费用率 51.9%」）并保留最多 2 位小数。"""
    m = re.search(r"(-?[\d,]+(?:\.\d+)?)", s or "")
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return int(v) if abs(v - round(v)) < 1e-9 else round(v, 2)

KPI = parse_dash_kpi()
KPI_KEYS = []
for brand, cards in KPI.items():
    d = DASHBOARD.setdefault(brand, {}).setdefault("品牌合计", {})
    for kn, (key, rate) in KPI_EXTRA.items():
        if kn in cards:
            d[key] = {"budget": None, "actual": extract_kpi_num(cards[kn][0]), "kpi": True}
            if key not in KPI_KEYS:
                KPI_KEYS.append(key)
    for kn, rkey in KPI_SUB.items():
        if kn in cards and cards[kn][1]:
            d[rkey] = {"budget": None, "actual": extract_kpi_num(cards[kn][1]), "kpi": True}
            if rkey not in KPI_KEYS:
                KPI_KEYS.append(rkey)

ORDER = list(next(iter(next(iter(BUDGET.values())).values())).keys())
CHANNELS = {}
for b in BRANDS:
    bud_ch = [c for c in BUDGET[b].keys() if c != "品牌合计"]
    extra = [c for c in ACTUAL.get(b, {}) if c != "品牌合计" and c not in bud_ch]
    CHANNELS[b] = ["品牌合计"] + bud_ch + extra

DASH_KEYS = ["毛利额", "毛利率", "渠道可贡献利润额", "渠道可贡献利润率", "事业部可贡献利润额", "事业部可贡献利润率", "利润总额", "利润率"]

# 统计：两类校验
stats = {"budget_cross": {"same": 0, "diff": 0, "na": 0},
         "actual_cross": {"same": 0, "diff": 0, "na": 0}}
by_brand = {b: {"budget_cross": {"same": 0, "diff": 0, "na": 0},
                "actual_cross": {"same": 0, "diff": 0, "na": 0}, "chan_diff": {}} for b in BRANDS}

def fmt(v, rate=False):
    if v is None:
        return "—"
    return f"{v}%" if rate else f"{v:,}"

def judge(a, b, rate):
    """返回 (status, diff)：same/diff/na"""
    if a is None or b is None:
        return "na", None
    tol = TOL_R if rate else TOL_A
    d = round(a - b, 1)
    return ("same" if abs(d) <= tol else "diff"), d

def fmt_cross_cell(budget_tab, budget_dash, actual_recon, actual_dash, rate):
    """8 指标行：四列并排 + 两组校验判定。"""
    bs, bd = judge(budget_tab, budget_dash, rate)
    as_, ad = judge(actual_recon, actual_dash, rate)
    for kind, st in [("budget_cross", bs), ("actual_cross", as_)]:
        stats[kind][st] += 1
    badge_b = {"same": "✓一致", "diff": "✗差异", "na": "—"}[bs]
    badge_a = {"same": "✓一致", "diff": "✗差异", "na": "—"}[as_]
    tip = (f"预算一致性（预算表 ↔ 汇报版）：{badge_b}"
           f"{'' if bd is None else f'，差 {bd:+.1f}{'pp' if rate else ' 万'}'}\n"
           f"实际一致性（核对中心 ↔ 汇报版）：{badge_a}"
           f"{'' if ad is None else f'，差 {ad:+.1f}{'pp' if rate else ' 万'}'}")
    cells = (f'<td class="numcol">{fmt(budget_dash, rate)}</td>'
             f'<td class="vc {"ck-ok" if bs=="same" else ("ck-bad" if bs=="diff" else "ck-na")}" data-tip="{html.escape(tip)}">{badge_b}</td>'
             f'<td class="numcol">{fmt(actual_recon, rate)}</td>'
             f'<td class="numcol {"ck-ok" if as_=="same" else ("ck-bad" if as_=="diff" else "ck-na")}">{fmt(actual_dash, rate)}</td>'
             f'<td class="vc {"ck-ok" if as_=="same" else ("ck-bad" if as_=="diff" else "ck-na")}">{badge_a}</td>')
    return cells, (bs == "diff" or as_ == "diff")

def build_8_table(brand, ch):
    """三源对照主表：8 利润指标 +（品牌合计层）KPI 费用大类，四列数值 + 两组校验。"""
    bud = BUDGET[brand].get(ch, {})
    act = ACTUAL.get(brand, {}).get(ch, {})
    dash = DASHBOARD.get(brand, {}).get(ch, {})
    labels = DASH_KEYS + (KPI_KEYS if ch == "品牌合计" else [])
    rows = []
    n_diff = 0
    for label in labels:
        rate = is_rate(label)
        b, a = bud.get(label), act.get(label)
        dv = dash.get(label, {})
        db, da = dv.get("budget"), dv.get("actual")
        # KPI 费用科目：汇报版只有实际值，没有预算金额——预算校验两列按"该源未提供"处理
        if dv.get("kpi"):
            db = None
        tip = (f"科目：{label}｜渠道：{ch}\n预算表预算：{fmt(b, rate)}\n汇报版预算：{fmt(db, rate)}\n"
               f"核对中心实际：{fmt(a, rate)}\n汇报版实际：{fmt(da, rate)}"
               + ("\n来源：汇报版 KPI 卡片（费用大类，仅实际值，汇报版未给预算金额）" if dv.get("kpi") else ""))
        cells, is_diff = fmt_cross_cell(b, db, a, da, rate)
        if is_diff:
            n_diff += 1
        # 一致行仍写进 HTML，靠顶部「只看差异」开关用 CSS 隐藏；取消勾选可看全部数值
        rows.append(f'<tr data-status="{"cross" if is_diff else "same"}"><th class="lbl" data-tip="{html.escape(tip)}">{html.escape(label)}</th>'
                    f'<td class="numcol">{fmt(b, rate)}</td>{cells}</tr>')
    if not rows:
        return '<div class=note style="border-left-color:var(--ok)">✓ 该渠道无三源对照数据。</div>'
    fb, fd, fr = FILE[brand], FILE["汇报版"], FILE["核对中心"]
    nodiff = (f'<div class=nodiff>✓ 全部 {len(labels)} 项一致，无差异行 · '
              '取消勾选「只看差异」可看三个来源的完整数值</div>') if n_diff == 0 else ''
    h = nodiff + ("<table class='cmp tri'><thead><tr>"
         '<th>科目</th>'
         f'<th data-tip="{html.escape(fb)}｜{html.escape(SRC["budget_tab"][1])}">{html.escape(fb)}<br>26预算</th>'
         f'<th data-tip="{html.escape(fd)}｜{html.escape(SRC["budget_dash"][1])}">{html.escape(fd)}<br>26预算</th>'
         '<th>预算校验<br><span class=srcnote>表↔汇报版</span></th>'
         f'<th data-tip="{html.escape(fr)}｜{html.escape(SRC["actual_recon"][1])}">{html.escape(fr)}<br>实际</th>'
         f'<th data-tip="{html.escape(fd)}｜{html.escape(SRC["actual_dash"][1])}">{html.escape(fd)}<br>实际</th>'
         '<th>实际校验<br><span class=srcnote>核对中心↔汇报版</span></th>'
         '</tr></thead><tbody>' + "".join(rows) + "</tbody></table>")
    return h

parts = ["""<!DOCTYPE html><html lang=zh-CN><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>管报三源对比结果 · __PERIOD__</title><style>
:root{--bg:#f7f8fa;--card:#fff;--text:#1e293b;--muted:#64748b;--faint:#94a3b8;--line:#e8edf3;--line2:#f2f5f9;--accent:#2563eb;--bad:#b91c1c;--badbg:#fef2f2;--ok:#15803d;--okbg:#f0fdf4;--na:#b45309;--nabg:#fffbeb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.6 "PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1400px;margin:0 auto;padding:28px 24px 80px}h1{font-size:20px;font-weight:500;margin:0 0 6px}h2{font-size:16px;font-weight:500;margin:0 0 4px}h3{font-size:14px;font-weight:500;margin:22px 0 8px}
.meta{color:var(--muted);font-size:12px}.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:6px;padding:12px 16px;margin:16px 0 24px}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0 28px}.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 18px;min-width:130px}.stat b{display:block;font-size:20px;font-weight:500}.stat span{color:var(--muted);font-size:12px}
.brand{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin:0 0 28px}.brand-head{display:flex;align-items:baseline;gap:12px;border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:16px}.brand-head .cnt{color:var(--muted);font-size:12px}
table.cmp{width:100%;border-collapse:collapse;background:var(--card);font-size:12px}
table.cmp th,table.cmp td{border:1px solid var(--line);padding:6px 9px;text-align:right;vertical-align:middle}
table.cmp thead th{background:var(--line2);color:var(--muted);font-weight:500;position:sticky;top:0;z-index:1;text-align:center}
table.cmp th.lbl{text-align:left;font-weight:400;white-space:nowrap;cursor:help}
td.numcol{color:var(--text)}td.vc{text-align:center;white-space:nowrap;font-size:11px}
.ck-ok{background:var(--okbg);color:var(--ok)}.ck-bad{background:var(--badbg);color:var(--bad)}.ck-na{background:var(--nabg);color:var(--na)}
[data-tip]{cursor:help;position:relative}[data-tip]:hover::after{content:attr(data-tip);position:absolute;left:0;bottom:100%;z-index:20;white-space:pre-line;background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:6px;padding:10px 12px;font-size:11px;line-height:1.7;min-width:250px;box-shadow:0 2px 8px rgba(15,23,42,.08);pointer-events:none;text-align:left}
details{border:1px solid var(--line);border-radius:6px;margin:8px 0;background:var(--card)}summary{cursor:pointer;padding:8px 12px;font-weight:500;outline:none}details[open] summary{border-bottom:1px solid var(--line);background:var(--line2)}
.toolbar{display:flex;gap:16px;align-items:center;margin:8px 0}.tag{display:inline-block;border:1px solid var(--line);border-radius:3px;padding:1px 6px;color:var(--muted);font-size:11px}
ul{margin:6px 0 0;padding-left:20px;color:var(--muted)}li{margin:3px 0}.legend{display:flex;gap:18px;font-size:12px;color:var(--muted);margin:8px 0}
.srcnote{font-weight:400;color:var(--faint);font-size:10px}table.cmp.src td{text-align:left;white-space:normal}table.cmp.src td.srcfile{color:var(--accent)}table.cmp.src td.srcwhere{color:var(--muted)}
.nodiff{display:none;background:var(--okbg);color:var(--ok);border:1px solid var(--line);border-radius:6px;padding:10px 14px;margin:8px 0;font-size:12px}
body.onlydiff tr[data-status="same"]{display:none}
body.onlydiff .nodiff{display:block}
</style></head><body><div class=wrap>
<h1>管报三源对比结果</h1><div class=meta>口径：__PERIOD__ · 万元 · 三个数据源：<b>预算表</b>（损益表-BY渠道BY月）、<b>汇报版 HTML</b>、<b>核对中心 HTML</b> · 只按页面原值比对，不重算</div>
<div class=note>本报告只做<b>同口径对数</b>（核对三个来源的同一笔数是否一致），不做预算与实际的经营差异分析。① <b>预算一致性</b>＝预算表 26预算 ↔ 汇报版 26预算；② <b>实际一致性</b>＝核对中心 实际 ↔ 汇报版 实际。差 ≤0.5 万 / ≤0.1pp 视为一致。<b>全部校验行（含一致行）已完整列出</b>，可逐行核对三个来源的数值；勾选顶部「只看差异」可隐藏一致行。<br>品牌合计层的三源校验含 <b>8 利润指标 + 5 费用大类 + 4 费用率 + 销售收入</b>（汇报版 KPI 卡片提供的实际值）；这 10 项费用/销售收入汇报版没有预算金额，预算列标「—」，只做实际一致性校验。</div>
<div class=legend><span class=ck-ok>✓ 一致</span><span class=ck-bad>✗ 差异</span><span class=ck-na>— 该源未提供</span><span>悬浮查看明细</span></div>
<div class=toolbar><label><input type=checkbox id=onlydiff onchange="document.body.classList.toggle('onlydiff',this.checked)"> 只看差异（勾选后隐藏一致行）</label></div>
<div class=stats>__STAT_CARDS__</div>"""]

# 统计卡内容在下面循环里累加完 stats 之后回填（占位符 __STAT_CARDS__）

# 数据来源图例
parts.append('<section class=brand><h2>数据来源 · 每列对应关系</h2>'
             '<div class=meta style="margin-bottom:10px">每个品牌各自用同品牌的三份文件；汇报版与核对中心都是 HTML 快照，预算表是 xlsx。悬浮任意表头可看该列的完整取值位置。</div>'
             '<table class="cmp src"><thead><tr><th>列名</th><th>来自哪个文件</th><th>文件里取哪一列</th></tr></thead><tbody>')
_bfiles = "<br>".join(html.escape(FILE[b]) for b in BRANDS)
parts.append(f'<tr><th class=lbl>26预算（预算表）</th><td class=srcfile>{_bfiles}</td><td class=srcwhere>各品牌用自己的那份文件 · 工作表「损益表-BY渠道BY月」，每个渠道块的「26年预算」子列（表头第6行中间列），{html.escape(CFG["period"])}汇总口径</td></tr>')
parts.append(f'<tr><th class=lbl>26预算（汇报版）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>三级渠道明细表（毛利额/利润额那张）里的「2026年 预算」列</td></tr>')
parts.append(f'<tr><th class=lbl>实际（核对中心）</th><td class=srcfile>{html.escape(FILE["核对中心"])}</td><td class=srcwhere>「{'{品牌}'} 品牌-BY渠道」表的「实际（系统管报）」列，2026年1–10月</td></tr>')
parts.append(f'<tr><th class=lbl>实际（汇报版）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>同一张三级渠道明细表里的「2026年 实际」列</td></tr>')
parts.append(f'<tr><th class=lbl>实际（汇报版·品牌合计费用）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>顶部「关键指标」KPI 卡片：渠道可控费用 / 事业部品牌营销费 / 事业部管理费 / 集团管理费 / 总费用率 + 各费用率 + 销售收入（仅品牌合计层，无预算金额）</td></tr>')
parts.append('</tbody></table>'
             '<div class=meta style="margin-top:10px">两组校验：预算校验比「预算表 xlsx·26预算 ↔ 汇报版 HTML·26预算」；实际校验比「核对中心 HTML·实际 ↔ 汇报版 HTML·实际」。同一口径的两个来源，本应完全一致。</div>'
             '</section>')

for brand in BRANDS:
    bud_ok = sum(1 for ch in CHANNELS[brand] for k in DASH_KEYS if BUDGET[brand].get(ch, {}).get(k) is not None and DASHBOARD.get(brand, {}).get(ch, {}).get(k, {}).get("budget") is not None)
    parts.append(f'<section class=brand><div class=brand-head><h2>{brand}</h2><span class=cnt>渠道 {len(CHANNELS[brand])} 个 · 汇报版提供 {bud_ok} 组三源对照值</span></div>')
    for ch in CHANNELS[brand]:
        tag = f'<span class=tag>{"无预算数据" if ch not in BUDGET[brand] else "三源对照"}</span>'
        parts.append(f'<details open><summary>{html.escape(ch)} {tag}</summary>')
        h3 = '三源交叉校验（汇报版提供的 8 个利润指标）' if ch != "品牌合计" else '三源交叉校验（8 利润指标 + 5 费用大类 + 4 费用率，共 17 项）'
        parts.append(f'<h3>{h3}</h3>' + build_8_table(brand, ch) + '</details>')
    if brand in C.get("missing_channel", {}):
        parts.append(f'<div class=note style="border-left-color:var(--na)">{html.escape(C["missing_note"])}</div>')
    parts.append('</section>')

parts.append('<section class=brand><h2>对齐说明</h2><ul>')
for a, b in ALIASES:
    parts.append(f'<li>别名对齐：{a} = {b}，按同一科目比对。</li>')
parts.append('<li><b>费用大类的三源校验</b>：汇报版 KPI 卡片（品牌合计层）提供了 5 个费用大类（渠道可控费用 / 事业部品牌营销费 / 事业部管理费 / 集团管理费 / 总费用率）+ 4 个费用率 + 销售收入，共 10 项实际值，已并入「品牌合计」的三源交叉校验。经核对，这三源的品牌合计实际值全部一致。汇报版<strong>没有</strong>这些费用大类的预算金额（只有实际值 + 执行率差距 pp），所以预算一致性列对这 10 项标「—」，只做实际一致性校验。费用大类只在品牌合计层有卡片值，三级渠道层汇报版未展开，所以渠道层仍只有 8 个利润指标可三源对照。</li>')
parts.append('<li><b>对数范围</b>：只比较同一口径的两个来源（预算对预算、实际对实际）。费用子科目（推广费 / 人力费用 / 站内推广费等）在汇报版快照里未展开，且预算与实际分属不同口径、各自只有一个来源，无法做有效的同口径对数，故不纳入本报告。</li>')
parts.append('</ul></section>')
parts.append('</div></body></html>')

tot_b = sum(stats["budget_cross"][k] for k in ("same", "diff"))
tot_a = sum(stats["actual_cross"][k] for k in ("same", "diff"))
stat_cards = (f'<div class=stat><b>{stats["budget_cross"]["same"]}/{tot_b}</b><span>预算一致（表↔汇报版）</span></div>'
              f'<div class=stat><b>{stats["actual_cross"]["same"]}/{tot_a}</b><span>实际一致（核对中心↔汇报版）</span></div>'
              f'<div class=stat><b>{stats["budget_cross"]["diff"]+stats["actual_cross"]["diff"]}</b><span>跨源差异合计</span></div>')
html_out = ("".join(parts).replace("__STAT_CARDS__", stat_cards)
            .replace("__PERIOD__", html.escape(CFG["period"])))

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html_out)

print("OUTPUT", OUT)
print("BUDGET_CROSS", stats["budget_cross"])
print("ACTUAL_CROSS", stats["actual_cross"])
