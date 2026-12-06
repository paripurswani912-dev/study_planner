"""PDF (ReportLab) and TXT exporters for pending tasks with category and selection filters."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.planning import Task

PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High", 4: "Urgent"}


def export_tasks_txt(tasks: list[Task], filter_summary: str) -> bytes:
    """Render filtered tasks as a clean UTF-8 plain-text checklist."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "STUDY PLANNER — PENDING TASKS EXPORT",
        f"Generated: {now_str}",
        f"Filters:   {filter_summary}",
        f"Count:     {len(tasks)}",
        "=" * 72,
        "",
    ]

    if not tasks:
        lines.append("(No tasks matched the selected filters.)")
    else:
        for idx, task in enumerate(tasks, start=1):
            checkbox = "[x]" if task.status == "done" else "[ ]"
            track_lbl = task.track.name if task.track else "General"
            cat_lbl = f" / {task.category}" if task.category else ""
            prio_lbl = PRIORITY_LABELS.get(task.priority, "Medium")
            energy_lbl = task.energy_level.capitalize()
            est_lbl = f"{task.estimated_minutes}m" if task.estimated_minutes else "—"
            due_lbl = task.due_at.strftime("%Y-%m-%d") if task.due_at else "No due date"
            lines.append(f"{idx}. {checkbox} {task.title}")
            lines.append(
                f"   Track: {track_lbl}{cat_lbl} | Priority: {prio_lbl} | "
                f"Energy: {energy_lbl} | Est: {est_lbl} | Due: {due_lbl}"
            )
            if task.description:
                lines.append(f"   Notes: {task.description.strip()}")
            lines.append("")

    return "\n".join(lines).encode("utf-8")


def export_tasks_pdf(tasks: list[Task], filter_summary: str) -> bytes:
    """Render filtered tasks as a styled ReportLab PDF matching the official palette."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="Study Planner — Tasks Export",
    )

    styles = getSampleStyleSheet()
    title_style = styles["Heading1"]
    title_style.textColor = colors.HexColor("#3A405A")
    title_style.fontSize = 16

    meta_style = styles["Normal"]
    meta_style.textColor = colors.HexColor("#685044")
    meta_style.fontSize = 9.5

    cell_style = styles["Normal"]
    cell_style.fontSize = 8.5
    cell_style.leading = 11

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story = [
        Paragraph("Study Planner — Tasks Export", title_style),
        Paragraph(
            f"Generated: {xml_escape(now_str)} &nbsp;|&nbsp; Filters: {xml_escape(filter_summary)} &nbsp;|&nbsp; Total: {len(tasks)}",
            meta_style,
        ),
        Spacer(1, 6 * mm),
    ]

    if not tasks:
        story.append(Paragraph("No tasks matched the selected filters.", cell_style))
    else:
        table_data = [["#", "Task", "Track / Category", "Prio", "Energy", "Est.", "Due"]]
        for idx, task in enumerate(tasks, start=1):
            track_cat = task.track.name if task.track else "General"
            if task.category:
                track_cat = f"{track_cat} ({task.category})"
            table_data.append(
                [
                    str(idx),
                    Paragraph(xml_escape(task.title), cell_style),
                    Paragraph(xml_escape(track_cat), cell_style),
                    PRIORITY_LABELS.get(task.priority, "Med"),
                    task.energy_level.capitalize(),
                    f"{task.estimated_minutes}m" if task.estimated_minutes else "—",
                    task.due_at.strftime("%Y-%m-%d") if task.due_at else "—",
                ]
            )

        table = Table(
            table_data,
            colWidths=[9 * mm, 64 * mm, 38 * mm, 18 * mm, 19 * mm, 14 * mm, 20 * mm],
            repeatRows=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3A405A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF9F7")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E5E0D8")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(table)

    doc.build(story)
    return buf.getvalue()
