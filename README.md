# CSV to SQL Skill

A TRAE skill that converts CSV / pasted table text into MySQL `CREATE TABLE` SQL and a data quality report.

## Features

- Infers column types: `INT`, `BIGINT`, `DECIMAL(18,2)`, `DATE`, `VARCHAR(n)`
- Detects blank cells, fully duplicated rows, mixed-type columns and candidate primary key conflicts
- Generates `CREATE TABLE` with auto-increment `id`, `InnoDB`, `utf8mb4` and `NOT NULL` / `NULL`
- Suggests indexes for date and `*_id` columns
- Deterministic Python script handles parsing, counting and DDL generation; the agent only renders the Markdown report

## Files

- `SKILL.md` — skill definition and workflow
- `scripts/analyze_csv.py` — CSV parser, type inference, quality checks and SQL generator
- `references/report-format.md` — required Markdown report layout
- `examples/orders.csv` — sample input used for the demo

## Usage

```bash
python3 scripts/analyze_csv.py --file examples/orders.csv --table orders
```

Or with pasted text:

```bash
python3 scripts/analyze_csv.py --text "订单号,客户姓名,金额
1001,张三,99.50" --table orders
```

Sample output for `examples/orders.csv` (4 rows × 5 columns):

- `订单号` → `INT NOT NULL`, `1003` appears twice
- `客户姓名` → `VARCHAR(20) NOT NULL`
- `金额` → `VARCHAR(20) NOT NULL`, mixed type: 3 numeric, 1 text (`abc` at row 3)
- `下单日期` → `DATE NULL`, 1 blank
- `备注` → `VARCHAR(20) NULL`, 1 blank
- SQL always adds `id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY`

## Limitations

- Infers schema only from the provided data; it does not connect to or execute against a database.
- Mixed-type columns and ambiguous primary keys are flagged for manual confirmation.
- `VARCHAR` lengths are based on the sample; review them before production use.