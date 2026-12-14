"""系列维度三源对数报告生成。读取 series_data.json，输出带差异标注的 HTML。
所有可变项来自 config.json。"""
import json, html, re, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
C = CFG["series"]
BASE = CFG["base_dir"]
TOL_A, TOL_R = CFG.get("tol_amount", 0.5), CFG.get("tol_rate", 0.1)
OUT = C["output"] if os.path.isabs(C["output"]) else os.path.join(BASE, C["output"])
DATA = json.load(open(os.path.join(ROOT, "series_data.json"), encoding="utf-8"))
BUDGET, RECON, DASH, KPI, SERIES = DATA["BUDGET"], DATA["RECON"], DATA["DASH"], DATA["KPI"], DATA["SERIES"]
BRANDS = CFG["brands"]

FILE = dict(C["file_display"])
SRC = {
    "budget_tab": "工作表「损益表-BY产品列」· 品牌/系列行的「26年预算」子列（第3行指标×第4行子列，1–10月汇总）",
    "budget_dash": "4 张系列明细表（毛利额/渠道可控利润/事业部可贡献利润/利润总额）里的「2026年 预算」列",
    "actual_recon": "「{品牌} 品牌-BY系列」表的「实际（系统管报）」列，2026年1–10月",
    "actual_dash": "同一张系列明细表里的「2026年 实际」列",
    "kpi": "顶部「关键指标」KPI 卡片：渠道可控费用/事业部品牌营销费/事业部管理费/集团管理费/总费用率（仅品牌合计层，无预算金额）",
}

# 8 个利润指标：所有系列由 4 张系列明细表提供，做预算+实际两组对数
# (显示名, 预算表键, 核对中心键, 汇报版键, 是否率)
SERIES_METRICS = [
    ("毛利额", "毛利额", "毛利额", "毛利额", False),
    ("毛利率", "毛利率", "毛利率", "毛利率", True),
    ("渠道可贡献利润额", "渠道可贡献利润额", "渠道可贡献利润额", "渠道可贡献利润额", False),
    ("渠道可贡献利润率", "渠道可贡献利润率", "渠道可贡献利润率", "渠道可贡献利润率", True),
    ("事业部可贡献利润额", "事业部可控利润", "事业部可贡献利润额", "事业部可控利润", False),
    ("事业部可贡献利润率", "事业部可控利润率", "事业部可贡献利润率", "事业部可控利润率", True),
    ("利润总额", "利润总额", "利润总额", "利润总额", False),
    ("利润率", "利润率", "利润率", "利润率", True),
]
# KPI 卡片额外项：仅品牌合计层，汇报版只有实际值、无预算金额
# (显示名, 预算表键, 核对中心键, KPI卡片键, 是否率)
KPI_EXTRA = [
    ("销售收入", "销售收入", "销售收入", "销售收入", False),
    ("渠道可控费用", "渠道可控费用", "渠道可控费用", "渠道可控费用", False),
    ("事业部品牌营销费", "事业部品牌营销费", "事业部品牌营销", "事业部品牌营销费", False),
    ("事业部管理费", "事业部管理费", "事业部管理费", "事业部管理费", False),
    ("集团管理费", "集团管理费", "集团管理费", "集团管理费", False),
    ("总费用率", "总费率", "总费用率", "总费用率", True),
]
KPI_RATE = {"总费用率"}
DASH_KEYS = set(m[3] for m in SERIES_METRICS)

stats = {"budget_cross": {"same": 0, "diff": 0, "na": 0},
         "actual_cross": {"same": 0, "diff": 0, "na": 0}}
by_brand = {b: {"budget_cross": {"same": 0, "diff": 0, "na": 0},
                "actual_cross": {"same": 0, "diff": 0, "na": 0}} for b in BRANDS}


def is_rate(k):
    return k in KPI_RATE or k in {"毛利率", "利润率", "渠道可贡献利润率", "事业部可贡献利润率",
                                   "渠道可控费率", "事业部品牌营销费率", "事业部管理费率", "集团管理费率", "总费用率"}


def rate_of_actual(k):
    return is_rate(k)


def fmt(v, rate):
    if v is None:
        return "—"
    return f"{v:.1f}%" if rate else f"{v:,.0f}"


def judge(b, a, rate):
    if b is None or a is None:
        return "na"
    return "same" if abs(b - a) <= (TOL_R if rate else TOL_A) else "diff"


def badge(st):
    return {"same": "✓一致", "diff": "✗差异", "na": "—"}[st]


def cellcls(st):
    return {"same": "ck-ok", "diff": "ck-bad", "na": "ck-na"}[st]


def fmt_cross_cell(b, db, a, da, rate, bkey, ch):
    """返回 (预算校验列HTML, 核对中心实际列HTML, 汇报版实际列HTML, 实际校验列HTML, 是否差异)"""
    bs = ("na" if bkey not in BUDGET[ch] else judge(b, db, rate))
    # 预算表无此系列
    if bkey not in BUDGET[ch]:
        bs = "na"
    as_ = judge(a, da, rate)
    for grp, st in (("budget_cross", bs), ("actual_cross", as_)):
        pass
    btip = (f"品牌：{ch}｜系列：{bkey}\n预算一致性：预算表 26预算 vs 汇报版 26预算\n"
            f"预算表：{fmt(b, rate)}\n汇报版：{fmt(db, rate)}\n"
            + ("汇报版未提供预算金额" if db is None else ""))
    atip = (f"品牌：{ch}｜系列：{bkey}\n实际一致性：核对中心 实际 vs 汇报版 实际\n"
            f"核对中心：{fmt(a, rate)}\n汇报版：{fmt(da, rate)}")
    return bs, as_, btip, atip


def build_table(brand, se, kpi_mode=False):
    """三源对照表：品牌合计层含 8 利润指标 + KPI 费用大类；系列层含 8 利润指标。"""
    bud = BUDGET[brand].get(se, {})
    recon_col = se if se != "品牌合计" else brand + "合计"
    rec = RECON.get(brand, {})
    dash = DASH[brand].get(se, {})
    rows = []
    # 条目结构：(显示名, 预算表键, 核对中心键, 汇报版取值方式, 是否率)
    # 汇报版取值方式: ("detail", dash键) 或 ("kpi", kpi键)
    entries = [(d, bk, rk, ("detail", dk), rate) for d, bk, rk, dk, rate in SERIES_METRICS]
    if kpi_mode:
        entries += [(d, bk, rk, ("kpi", kk), rate) for d, bk, rk, kk, rate in KPI_EXTRA]
    for disp, bkey, rkey, dsrc, rate in entries:
        b = bud.get(bkey)
        if dsrc[0] == "detail":
            dbv = dash.get(dsrc[1], {}).get("b")
            a = rec.get(rkey, {}).get(recon_col)
            dav = dash.get(dsrc[1], {}).get("a")
        else:  # kpi：汇报版只有实际值，无预算金额
            dbv = None
            a = rec.get(rkey, {}).get(recon_col)
            kp = KPI[brand]
            dav = kp.get(dsrc[1])
        bs, as_, btip, atip = fmt_cross_cell(b, dbv, a, dav, rate, se, brand)
        stats["budget_cross"][bs] += 1
        stats["actual_cross"][as_] += 1
        by_brand[brand]["budget_cross"][bs] += 1
        by_brand[brand]["actual_cross"][as_] += 1
        # 预算表无此系列的说明
        no_bseries = se not in BUDGET[brand]
        bcell = ('<td class="vc ck-na" data-tip="预算表无此系列">无此系列</td>' if no_bseries
                 else f'<td class="vc {cellcls(bs)}">{badge(bs)}</td>')
        acell = f'<td class="vc {cellcls(as_)}" data-tip="{html.escape(atip)}">{badge(as_)}</td>'
        isdiff = (bs == "diff" or as_ == "diff")
        tip = f"科目：{disp}｜品牌：{brand}｜系列：{se}\n预算表预算：{fmt(b, rate)}\n汇报版预算：{fmt(dbv, rate)}\n核对中心实际：{fmt(a, rate)}\n汇报版实际：{fmt(dav, rate)}"
        rows.append((isdiff, f'<tr data-status="{"cross" if isdiff else "same"}"><th class="lbl" data-tip="{html.escape(tip)}">{html.escape(disp)}</th>'
                     f'<td class="numcol">{fmt(b, rate)}</td><td class="numcol">{fmt(dbv, rate)}</td>'
                     f'<td class="vc {cellcls(bs)}" data-tip="{html.escape(btip)}">{badge(bs) if not no_bseries else "无此系列"}</td>'
                     f'<td class="numcol">{fmt(a, rate)}</td><td class="numcol">{fmt(dav, rate)}</td>{acell}</tr>'))
    n_diff = sum(1 for x in rows if x[0])
    nodiff = (f'<div class=nodiff>✓ 全部 {len(rows)} 项一致，无差异行 · '
              '取消勾选「只看差异」可看三个来源的完整数值</div>') if n_diff == 0 else ''
    fb = FILE[brand]
    h = ("<table class='cmp tri'><thead><tr>"
         '<th>科目</th>'
         f'<th data-tip="{html.escape(fb)}｜{html.escape(SRC["budget_tab"])}">{html.escape(fb)}<br>26预算</th>'
         f'<th data-tip="{html.escape(FILE["汇报版"])}｜{html.escape(SRC["budget_dash"])}">{html.escape(FILE["汇报版"])}<br>26预算</th>'
         '<th>预算校验<br><span class=srcnote>表↔汇报版</span></th>'
         f'<th data-tip="{html.escape(FILE["核对中心"])}｜{html.escape(SRC["actual_recon"])}">{html.escape(FILE["核对中心"])}<br>实际</th>'
         f'<th data-tip="{html.escape(FILE["汇报版"])}｜{html.escape(SRC["actual_dash"])}">{html.escape(FILE["汇报版"])}<br>实际</th>'
         '<th>实际校验<br><span class=srcnote>核对中心↔汇报版</span></th>'
         '</tr></thead><tbody>' + "".join(r for _, r in rows) + "</tbody></table>")
    return nodiff + h


parts = ["""<!DOCTYPE html><html lang=zh-CN><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>管报三源对比结果 · BY系列 · __PERIOD__</title><style>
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
<h1>管报三源对比结果 · BY 系列</h1><div class=meta>口径：__PERIOD__ · 万元 · 对应预算表「损益表-BY产品列」· 三个数据源：<b>预算表</b>、<b>汇报版 HTML</b>、<b>核对中心 HTML</b> · 只按页面原值比对，不重算</div>
<div class=note>本报告只做<b>同口径对数</b>（核对三个来源的同一笔数是否一致），不做预算与实际的经营差异分析。① <b>预算一致性</b>＝预算表 26预算 ↔ 汇报版 26预算；② <b>实际一致性</b>＝核对中心 实际 ↔ 汇报版 实际。差 ≤0.5 万 / ≤0.1pp 视为一致。<b>全部校验行（含一致行）已完整列出</b>，可逐行核对三个来源的数值；勾选顶部「只看差异」可隐藏一致行。<br>数据覆盖：系列明细表提供 <b>8 个利润指标</b>（毛利额 / 渠道可贡献利润 / 事业部可贡献利润 / 利润总额及各自率）；品牌合计层另有汇报版 KPI 卡片的费用大类实际值可核对。费用子科目在汇报版快照未展开，无法做同口径对数，不纳入。</div>
<div class=legend><span class=ck-ok>✓ 一致</span><span class=ck-bad>✗ 差异</span><span class=ck-na>— 该源未提供</span><span>悬浮查看明细</span></div>
<div class=toolbar><label><input type=checkbox id=onlydiff onchange="document.body.classList.toggle('onlydiff',this.checked)"> 只看差异（勾选后隐藏一致行）</label></div>
<div class=stats>__STAT_CARDS__</div>"""]

# 数据来源表
parts.append('<section class=brand><h2>数据来源 · 每列对应关系</h2>'
             '<div class=meta style="margin-bottom:10px">每个品牌各自用同品牌的三份文件；汇报版与核对中心都是 HTML 快照，预算表是 xlsx。悬浮任意表头可看该列完整取值位置。</div>'
             '<table class="cmp src"><thead><tr><th>列名</th><th>来自哪个文件</th><th>文件里取哪一列</th></tr></thead><tbody>')
_bfiles = "<br>".join(html.escape(FILE[b]) for b in BRANDS)
parts.append(f'<tr><th class=lbl>26预算（预算表）</th><td class=srcfile>{_bfiles}</td><td class=srcwhere>各品牌用自己的那份文件 · 工作表「损益表-BY产品列」，品牌/系列行的「26年预算」子列</td></tr>')
parts.append(f'<tr><th class=lbl>26预算（汇报版）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>4 张系列明细表的「2026年 预算」列</td></tr>')
parts.append(f'<tr><th class=lbl>实际（核对中心）</th><td class=srcfile>{html.escape(FILE["核对中心"])}</td><td class=srcwhere>「{'{品牌}'} 品牌-BY系列」表的「实际（系统管报）」列</td></tr>')
parts.append(f'<tr><th class=lbl>实际（汇报版）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>同一张系列明细表里的「2026年 实际」列</td></tr>')
parts.append(f'<tr><th class=lbl>实际（汇报版·费用）</th><td class=srcfile>{html.escape(FILE["汇报版"])}</td><td class=srcwhere>顶部 KPI 卡片：渠道可控费用 / 事业部品牌营销费 / 事业部管理费 / 集团管理费 + 各费用率（仅品牌合计层，无预算金额）</td></tr>')
parts.append('</tbody></table></section>')

for brand in BRANDS:
    parts.append(f'<section class=brand><div class=brand-head><h2>{brand}</h2>'
                 f'<span class=cnt>系列 {len(SERIES[brand])} 个</span></div>')
    for se in SERIES[brand]:
        is_total = (se == brand + "合计")
        tag = ('<span class=tag>缺失系列</span>' if se not in BUDGET[brand] and se != "空系列" else
               '<span class=tag>空系列</span>' if se == "空系列" else '<span class=tag>三源对照</span>')
        parts.append(f'<details open><summary>{html.escape(se)} {tag}</summary>')
        parts.append(build_table(brand, "品牌合计" if is_total else se, kpi_mode=is_total))
        parts.append('</details>')
    if brand in C.get("missing_series", {}):
        parts.append(f'<div class=note style="border-left-color:var(--na)">{html.escape(C["missing_note"])}</div>')
    parts.append('</section>')

parts.append('<section class=brand><h2>对齐说明</h2><ul>')
parts.append('<li>别名对齐：汇报版「事业部可贡献利润」= 预算表「事业部可控利润」= 核对中心「事业部可贡献利润额」；汇报版「渠道可控利润」= 预算表/核对中心「渠道可贡献利润额」；汇报版「未分系列」= 核对中心「空系列」，按同一口径对齐。</li>')
parts.append('<li>系列名差异：核对中心/汇报版有「空系列」（值为 0），预算表没有该系列；圣歌兰有「膜类」系列（实际有值、预算表无此系列）。这两类在预算列标注「无此系列」，不参与预算一致性统计，实际一致性照常核对。</li>')
parts.append('<li>覆盖范围：系列明细表只有 8 个利润指标（毛利额 / 渠道可贡献利润 / 事业部可贡献利润 / 利润总额及各自率）。品牌合计层叠加汇报版 KPI 卡片的费用大类实际值（渠道可控费用 / 事业部品牌营销费 / 事业部管理费 / 集团管理费 / 总费用率等），汇报版未给这些费用的预算金额，预算列标「—」，只做实际一致性校验。</li>')
parts.append('<li>对数范围：只比较同一口径的两个来源（预算对预算、实际对实际）。费用子科目（推广费 / 人力费用 / 站内推广费等）在汇报版快照里未展开，且预算与实际分属不同口径、各自只有一个来源，无法做有效同口径对数，故不纳入。</li>')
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
print("LEN", len(html_out))
print("BUDGET_CROSS", stats["budget_cross"])
print("ACTUAL_CROSS", stats["actual_cross"])
