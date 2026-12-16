"""Render database relationships and a data dictionary from mapped columns."""

from pathlib import Path
from app.models import Base


def generate():
    lines = [
        "# 数据库与数据字典",
        "",
        "UTC 时间以无时区 datetime 存储，出站序列化补 Z。Alembic 维护 schema。事件序号在 Trace 内唯一。",
        "",
        "```mermaid",
        "erDiagram",
    ]
    for table in Base.metadata.sorted_tables:
        if not table.foreign_keys:
            lines.append("    " + table.name)
        for fk in table.foreign_keys:
            lines.append(
                f'    {fk.column.table.name} ||--o{{ {table.name} : "{fk.parent.name}"'
            )
    lines.extend(["```", ""])
    for table in Base.metadata.sorted_tables:
        lines.extend([f"## {table.name}", "", "| 列 | 类型 | 可空 |", "|---|---|---|"])
        for column in table.columns:
            lines.append(
                f"| {column.name} | {column.type} | {'是' if column.nullable else '否'} |"
            )
        if table.indexes:
            lines.extend(
                [
                    "",
                    "索引覆盖 "
                    + "、".join(
                        sorted(
                            "+".join(c.name for c in i.columns) for i in table.indexes
                        )
                    )
                    + "。",
                ]
            )
        lines.append("")
    Path("docs/database.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    generate()
