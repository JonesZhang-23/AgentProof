import json
import os
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import Response
from fpdf import FPDF


def render(report, format):
    raw = json.dumps(report, ensure_ascii=False, indent=2)
    media = {"json": "application/json", "md": "text/markdown", "pdf": "application/pdf"}
    if format not in media:
        raise HTTPException(422, "Unknown export format")
    markdown = (
        "# AgentProof audit report\n\n"
        + report["summary"]
        + "\n\n## Evidence\n\n"
        + "\n".join("- " + evidence for evidence in report["evidence"])
        + "\n\n````json\n"
        + raw
        + "\n````\n"
    )
    content = raw if format == "json" else markdown
    if format == "pdf":
        pdf = FPDF()
        pdf.add_page()
        font = os.getenv("AUDIT_PDF_FONT")
        if font and Path(font).is_file():
            pdf.add_font("Audit", fname=font)
            pdf.set_font("Audit", size=9)
        else:
            pdf.set_font("Helvetica", size=9)
            content = (
                "AgentProof audit report\n\n"
                + "\n".join(report["evidence"])
                + "\n\n"
                + json.dumps(report, ensure_ascii=True, indent=2)
            )
        pdf.multi_cell(0, 5, content, wrapmode="CHAR")
        content = bytes(pdf.output())
    return Response(
        content,
        media_type=media[format],
        headers={"Content-Disposition": f"attachment; filename=audit-{report['id']}.{format}"},
    )
