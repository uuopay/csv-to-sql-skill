---
name: csv-to-sql
description: Convert CSV, Excel exports, or pasted table text into MySQL CREATE TABLE SQL with a data quality report. Use when the user asks to turn tabular data into SQL schema, infer column types, or check blanks, duplicates, mixed types, and candidate primary keys.
---

# CSV to SQL

Turn CSV text, a CSV file, or an Excel-exported table into a runnable MySQL `CREATE TABLE` statement plus a deterministic data-quality report.

## Workflow

1. Read the user's input (pasted text or uploaded file). Do not guess any counts.
2. Run the deterministic analyzer:

   ```bash
   python3 scripts/analyze_csv.py --file <path> --table <table_name>
   # or
   python3 scripts/analyze_csv.py --text "<csv text>" --table <table_name>
   ```

   Use `--json` when you only need machine-readable results. Use `--rename "OLD=NEW"` when a column name is malformed.
3. Copy the script's numbers, inferred types and SQL exactly. Do not alter counts or invent primary keys.
4. Render the final answer as Markdown following `references/report-format.md`:
   - 概览
   - 字段推断
   - 数据质量体检
   - 建表 SQL
   - 建议索引
   - 边界声明
5. Remind the user when a column is mixed-type, nullable, or a candidate key has duplicates.

## Rules

- Only infer from the provided data; never connect to a database or execute SQL.
- Always add `id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY`.
- Use `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4`.
- A column is `NOT NULL` only when the sample has no blank cells in that column.
- Numeric + text in the same column becomes `VARCHAR(n)` and is reported as mixed.
- Never claim the SQL is production-ready; tell the user to review warnings and lengths first.