#!/usr/bin/env python3
"""Deterministic CSV -> MySQL DDL + data-quality analyzer.

The skill agent should run this script for all counts, type inference and SQL.
It only inspects the provided text/file and never connects to a database.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

INT_RE = re.compile(r"^[+-]?\d+$")
DATE_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")


@dataclass
class ColumnInfo:
    name: str
    sql_type: str
    nullable: bool
    max_len: int = 0
    non_empty: int = 0
    blanks: int = 0
    kinds: Counter = field(default_factory=Counter)
    anomalies: list[tuple[int, str]] = field(default_factory=list)
    duplicate_values: list[tuple[str, int]] = field(default_factory=list)
    unique_non_empty: bool = False


def clean_headers(raw: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    headers: list[str] = []
    for idx, item in enumerate(raw, 1):
        name = item.strip().lstrip("\ufeff")
        if not name:
            name = f"column_{idx}"
        count = seen.get(name, 0) + 1
        seen[name] = count
        headers.append(name if count == 1 else f"{name}_{count}")
    return headers


def parse_csv(text: str) -> tuple[list[str], list[list[str]], str]:
    text = text.lstrip("\ufeff")
    sample = text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        pass
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader]
    rows = [row for row in rows if any(str(cell).strip() for cell in row)]
    if not rows:
        raise ValueError("CSV 内容为空")
    headers = clean_headers([str(c) for c in rows[0]])
    width = len(headers)
    data: list[list[str]] = []
    for row in rows[1:]:
        cells = [str(c).strip() for c in row]
        if len(cells) < width:
            cells += [""] * (width - len(cells))
        elif len(cells) > width:
            cells = cells[:width]
        data.append(cells)
    return headers, data, delimiter


def is_int(v: str) -> bool:
    return bool(INT_RE.match(v))


def is_decimal(v: str) -> bool:
    if not re.match(r"^[+-]?(\d+\.?\d*|\.\d+)$", v):
        return False
    try:
        Decimal(v)
        return True
    except InvalidOperation:
        return False


def is_date(v: str) -> bool:
    m = DATE_RE.match(v)
    if not m:
        return False
    try:
        date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return True
    except ValueError:
        return False


def classify(v: str) -> str:
    if is_int(v):
        return "int"
    if is_decimal(v):
        return "decimal"
    if is_date(v):
        return "date"
    return "text"


def infer_column(name: str, values: list[str]) -> ColumnInfo:
    non_empty = [v for v in values if v != ""]
    kinds = Counter(classify(v) for v in non_empty)
    blanks = len(values) - len(non_empty)
    max_len = max((len(v) for v in non_empty), default=0)

    if not non_empty:
        sql_type, kind_set = "VARCHAR(20)", set()
    elif kinds["int"] == len(non_empty):
        biggest = max(abs(int(v)) for v in non_empty)
        sql_type, kind_set = ("BIGINT" if biggest > 2_147_483_647 else "INT", {"int"})
    elif (kinds["int"] + kinds["decimal"]) == len(non_empty):
        sql_type, kind_set = "DECIMAL(18,2)", {"number"}
    elif kinds["date"] == len(non_empty):
        sql_type, kind_set = "DATE", {"date"}
    else:
        sql_type, kind_set = f"VARCHAR({max(20, max_len)})", {"text"}

    # Mixed type: some values parse as a non-text scalar and some as text.
    scalar = kinds["int"] + kinds["decimal"] + kinds["date"]
    mixed = scalar > 0 and kinds["text"] > 0

    anomalies: list[tuple[int, str]] = []
    if mixed:
        for i, value in enumerate(values, 1):
            if value and classify(value) == "text":
                anomalies.append((i, value))
    elif kind_set and kind_set != {"text"}:
        for i, value in enumerate(values, 1):
            if not value:
                continue
            if kind_set == {"number"} and not (is_int(value) or is_decimal(value)):
                anomalies.append((i, value))
            elif kind_set == {"int"} and not is_int(value):
                anomalies.append((i, value))
            elif kind_set == {"date"} and not is_date(value):
                anomalies.append((i, value))

    counter = Counter(non_empty)
    duplicate_values = sorted(
        [(val, n) for val, n in counter.items() if n > 1], key=lambda x: -x[1]
    )
    unique_non_empty = bool(non_empty) and blanks == 0 and not duplicate_values
    return ColumnInfo(
        name=name,
        sql_type=sql_type,
        nullable=blanks > 0,
        max_len=max_len,
        non_empty=len(non_empty),
        blanks=blanks,
        kinds=kinds,
        anomalies=anomalies,
        duplicate_values=duplicate_values,
        unique_non_empty=unique_non_empty,
    )


def q(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def build_sql(table: str, cols: list[ColumnInfo]) -> str:
    lines = ["CREATE TABLE " + q(table) + " ("]
    lines.append("  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY COMMENT '自动主键',")
    for idx, col in enumerate(cols):
        null_sql = "NULL" if col.nullable else "NOT NULL"
        suffix = "," if idx < len(cols) - 1 else ""
        lines.append(f"  {q(col.name)} {col.sql_type} {null_sql}{suffix}")
    lines.append(") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT=" + repr(table) + ";")
    return "\n".join(lines)


def kind_label(kinds: Counter) -> str:
    parts = []
    if kinds["int"]:
        parts.append(f"整数 {kinds['int']}")
    if kinds["decimal"]:
        parts.append(f"小数 {kinds['decimal']}")
    if kinds["date"]:
        parts.append(f"日期 {kinds['date']}")
    if kinds["text"]:
        parts.append(f"文本 {kinds['text']}")
    return " / ".join(parts) or "全空"


def render_markdown(
    source: str, headers: list[str], data: list[list[str]], cols: list[ColumnInfo], table: str
) -> str:
    rows, width = len(data), len(headers)
    blank_total = sum(c.blanks for c in cols)
    blank_detail = "；".join(
        f"{c.name} {c.blanks} 个" for c in cols if c.blanks
    ) or "无"
    full_dupes = sum(
        n - 1 for n in Counter(tuple(row) for row in data).values() if n > 1
    )

    out: list[str] = []
    out.append("# CSV/Excel 转 MySQL 建表 SQL 与数据质量体检")
    out.append("")
    out.append("## 概览")
    out.append(f"- 输入：{source}")
    out.append(f"- 规模：{rows} 行 × {width} 列")
    out.append(f"- 建议表名：`{table}`")
    out.append("")
    out.append("## 字段推断")
    out.append("| 列名 | 推断类型 | 可空 | 非空数 | 说明 |")
    out.append("|---|---|---|---:|---|")
    for c in cols:
        nullable = "是" if c.nullable else "否"
        extra = kind_label(c.kinds)
        if c.anomalies:
            extra += "（含异常值）"
        out.append(f"| {c.name} | {c.sql_type} | {nullable} | {c.non_empty} | {extra} |")
    out.append("")
    out.append("## 数据质量体检")
    out.append(f"- 空白单元格：{blank_total} 个（{blank_detail}）")
    out.append(f"- 完全重复行：{full_dupes} 行")
    mixed = [c for c in cols if c.kinds["text"] and (c.kinds["int"] + c.kinds["decimal"] + c.kinds["date"])]
    if mixed:
        for c in mixed:
            numeric = c.kinds["int"] + c.kinds["decimal"]
            rows_txt = "、".join(f"第 {i} 条（{v!r}）" for i, v in c.anomalies[:8])
            out.append(
                f"- 混合类型：{c.name}（数字 {numeric} / 文本 {c.kinds['text']}，异常行：{rows_txt}）"
            )
    else:
        out.append("- 混合类型：未发现")

    pk_hits = []
    for c in cols:
        pk_like = c.sql_type in {"INT", "BIGINT"} or c.name.lower().endswith("id") or c.name.endswith("编号") or c.name.endswith("号")
        if not pk_like:
            continue
        if c.unique_non_empty:
            pk_hits.append(f"{c.name}（唯一且非空）")
        elif c.duplicate_values:
            top = "、".join(f"{v} 出现 {n} 次" for v, n in c.duplicate_values[:5])
            pk_hits.append(f"{c.name}（可能主键冲突：{top}）")
    if pk_hits:
        out.append("- 可能主键检查：" + "；".join(pk_hits))
    else:
        out.append("- 可能主键检查：无唯一非空列，已自动追加 id 自增主键")
    out.append("")
    out.append("## 建表 SQL")
    out.append("```sql")
    out.append(build_sql(table, cols))
    out.append("```")
    out.append("")
    suggested = [c.name for c in cols if c.sql_type == "DATE" or c.name.endswith("_id") or c.name.lower().endswith("id")]
    out.append("## 建议索引")
    if suggested:
        for name in suggested:
            out.append(f"- `{name}`")
    else:
        out.append("- `id`（主键）")
    out.append("")
    out.append("## 边界声明")
    out.append("- 仅基于粘贴文本/上传文件推断，不连接数据库，也不执行任何 SQL。")
    out.append("- 混合类型列、空值和疑似主键冲突需人工确认后再上线。")
    out.append("- 列长度按当前样本最大值给出，若线上数据更长请调大 VARCHAR。")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="CSV -> MySQL CREATE TABLE SQL + quality report")
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--file", "-f", help="CSV file path")
    src.add_argument("--text", "-t", help="CSV text")
    parser.add_argument("--table", default="", help="table name (default: file stem or pasted_text)")
    parser.add_argument("--rename", action="append", default=[], metavar="OLD=NEW", help="rename column")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of Markdown")
    args = parser.parse_args()

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8-sig")
        source = Path(args.file).name
        default_table = Path(args.file).stem
    elif args.text is not None:
        text = args.text
        source = "粘贴文本"
        default_table = "pasted_text"
    else:
        text = sys.stdin.read()
        source = "标准输入"
        default_table = "pasted_text"

    headers, data, delimiter = parse_csv(text)
    rename = {}
    for item in args.rename:
        if "=" in item:
            old, new = item.split("=", 1)
            rename[old.strip()] = new.strip()
    headers = clean_headers([rename.get(h, h) for h in headers])

    table = (args.table or default_table).strip() or "pasted_text"
    table = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "_", table).strip("_") or "pasted_text"

    cols = [infer_column(name, [row[i] for row in data]) for i, name in enumerate(headers)]
    if args.json:
        import json

        payload = {
            "source": source,
            "table": table,
            "rows": len(data),
            "columns": width if (width := len(headers)) else 0,
            "fields": [
                {
                    "name": c.name,
                    "type": c.sql_type,
                    "nullable": c.nullable,
                    "blanks": c.blanks,
                    "kinds": dict(c.kinds),
                    "anomalies": [{"row": i, "value": v} for i, v in c.anomalies],
                    "duplicate_values": c.duplicate_values,
                }
                for c in cols
            ],
            "sql": build_sql(table, cols),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(source, headers, data, cols, table))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())