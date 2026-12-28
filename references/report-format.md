# Report Format

Use this exact section order. Keep numbers identical to the analyzer output.

```markdown
# CSV/Excel 转 MySQL 建表 SQL 与数据质量体检

## 概览
- 输入：
- 规模：N 行 × M 列
- 建议表名：

## 字段推断
| 列名 | 推断类型 | 可空 | 非空数 | 说明 |
|---|---|---|---|---|

## 数据质量体检
- 空白单元格：
- 完全重复行：
- 混合类型：
- 可能主键检查：

## 建表 SQL
```sql
CREATE TABLE ...
```

## 建议索引
- 

## 边界声明
- 仅基于粘贴文本/上传文件推断，不连接数据库，也不执行 SQL。
- 混合类型列、空值和疑似主键冲突需人工确认后再上线。
- 列长度按当前样本最大值给出，线上数据更长时需调大 VARCHAR。
```

## Rules

- `空白单元格` must list per-column counts.
- `混合类型` must list numeric/text counts and the row numbers of anomalies.
- If no unique non-null column exists, state that an `id` auto-increment primary key was added.
- Suggested indexes are only date columns and `*_id` columns; do not invent indexes.