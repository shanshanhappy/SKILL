# -*- coding: utf-8 -*-
"""公共工具：xlsx 读取（纯标准库）、HTML 表格解析、数值/判定。无第三方依赖。"""
import re
import html
import zipfile
import xml.etree.ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


# ---------- 通用 ----------
def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def clean_text(x):
    x = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", x)
    return clean(x)


def tables(s):
    """按 <table 起始位置切片，避免正则环视在段尾漏掉最后一张表。"""
    starts = [m.start() for m in re.finditer(r"(?is)<table\b", s)]
    ends = [m.end() for m in re.finditer(r"(?is)</table>", s)]
    out = []
    for a in starts:
        b = min([e for e in ends if e > a], default=len(s))
        out.append(s[a:b])
    return out


def rows_of(t, cleaner=None):
    cleaner = cleaner or clean
    out = []
    for r in re.split(r"(?=<tr\b)", t)[1:]:
        cells = [cleaner(c) for c in re.split(r"(?=<(?:th|td)\b)", r)[1:]]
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
    except (ValueError, TypeError):
        return None


def extract_num(s):
    """从可能带中文前缀的文本里取第一个数（如「费用率 51.9%」-> 51.9）。"""
    s = clean_text(s)
    m = re.match(r"^([+-]?[\d,]+(?:\.\d+)?)", s)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def rnd(v, rate):
    """页面显示值：金额整数万元，率 1 位小数百分比。"""
    if v is None:
        return None
    return round(v * 100, 1) if rate else round(v)


def judge(x, y, rate, tol_amt=0.5, tol_rate=0.1):
    if x is None or y is None:
        return "na"
    return "same" if abs(x - y) <= (tol_rate if rate else tol_amt) else "diff"


# ---------- xlsx（仅用标准库，不依赖 openpyxl） ----------
def col_letters(ref):
    return re.match(r"[A-Z]+", ref).group()


def col_num(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def num_col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def load_shared_strings(z):
    ss = []
    try:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall(NS + "si"):
            ss.append("".join(t.text or "" for t in si.iter(NS + "t")))
    except KeyError:
        pass
    return ss


def sheet_path(z, sheet_name=None, index=0):
    """按名称或序号定位 worksheet 文件路径。sheet_name 优先。"""
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rmap = {r.get("Id"): r.get("Target") for r in rels}
    sheets = list(wb.iter(NS + "sheet"))
    target = None
    if sheet_name:
        for sh in sheets:
            if sh.get("name") == sheet_name:
                target = rmap.get(sh.get(REL_NS + "id"))
                break
    if target is None:
        sh = sheets[index]
        target = rmap.get(sh.get(REL_NS + "id"))
    if target.startswith("/"):
        return target.lstrip("/")
    return "xl/" + target.lstrip("xl/")


def read_sheet_grid(xlsx_path, sheet_name=None, index=0):
    """返回 (grid, maxrow, maxcol)，grid[(行号, 列字母)] = 值（字符串/数字）。"""
    z = zipfile.ZipFile(xlsx_path)
    ss = load_shared_strings(z)
    sh = ET.fromstring(z.read(sheet_path(z, sheet_name, index)))
    grid = {}
    maxrow = 0
    maxcol = 0
    for row in sh.iter(NS + "row"):
        rn = int(row.get("r"))
        maxrow = max(maxrow, rn)
        for c in row.findall(NS + "c"):
            col = col_letters(c.get("r"))
            maxcol = max(maxcol, col_num(col))
            t = c.get("t")
            v = c.find(NS + "v")
            val = v.text if v is not None else None
            if t == "s" and val is not None:
                val = ss[int(val)]
            grid[(rn, col)] = val
    z.close()
    return grid, maxrow, maxcol
