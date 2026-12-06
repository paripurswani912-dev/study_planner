"""PDF (ReportLab) and TXT exporters for Study History summary reports."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.tracking import StudySession


def format_duration_hm(seconds: int | None) -> str:
    """Format duration in seconds as Hh Mm (or Mm)."""
    total_mins = max(0, int((seconds or 0) // 60))
    hours, mins = divmod(total_mins, 60)
    if hours:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"


def export_sessions_txt(
    sessions: list[StudySession], filter_summary: str, total_seconds: int
) -> bytes:
    """Render filtered study sessions as a UTF-8 plain-text study summary report."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "STUDY PLANNER — STUDY HISTORY SUMMARY REPORT",
        f"Generated:   {now_str}",
        f"Filters:     {filter_summary}",
        f"Sessions:    {len(sessions)}",
        f"Total Time:  {format_duration_hm(total_seconds)}",
        "=" * 76,
        "",
    ]
    if not sessions:
        lines.append("(No study sessions matched the selected filters.)")
    else:
        for idx, sess in enumerate(sessions, start=1):
            track_lbl = sess.track.name if sess.track else "General"
            subj_lbl = f" -> {sess.subject.name}" if sess.subject else ""
            topic_lbl = f" ({sess.topic.title})" if sess.topic else ""
            rating_lbl = f" | Focus: {sess.focus_rating}/5" if sess.focus_rating else ""
            lines.append(
                f"{idx}. [{sess.started_at.strftime('%Y-%m-%d %H:%M UTC')}] "
                f"{track_lbl}{subj_lbl}{topic_lbl}"
            )
            lines.append(
                f"   Mode: {sess.mode.capitalize()} | Status: {sess.status} | "
                f"Duration: {format_duration_hm(sess.actual_duration_seconds)}{rating_lbl}"
            )
            if sess.notes:
                lines.append(f"   Notes: {sess.notes.strip()}")
            lines.append("")

    return "\n".join(lines).encode("utf-8")


def export_sessions_pdf(
    sessions: list[StudySession],
    filter_summary: str,
    total_seconds: int,
    by_track: dict[str, int],
) -> bytes:
    """Render filtered study sessions as a ReportLab PDF matching the official 5-colour palette."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="Study Planner — Study History Summary",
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
    track_summary = ", ".join(
        f"{name}: {format_duration_hm(secs)}" for name, secs in by_track.items()
    ) or "None"

    story = [
        Paragraph("Study Planner — Study History Summary", title_style),
        Paragraph(
            f"Generated: {xml_escape(now_str)} &nbsp;|&nbsp; Filters: {xml_escape(filter_summary)} "
            f"&nbsp;|&nbsp; Sessions: {len(sessions)} &nbsp;|&nbsp; Total: {xml_escape(format_duration_hm(total_seconds))}",
            meta_style,
        ),
        Paragraph(f"By Track: {xml_escape(track_summary)}", meta_style),
        Spacer(1, 6 * mm),
    ]

    if not sessions:
        story.append(Paragraph("No study sessions matched the selected filters.", cell_style))
    else:
        table_data = [["Date (UTC)", "Track / Subject", "Topic / Notes", "Mode", "Duration", "Focus"]]
        for sess in sessions:
            track_name = sess.track.name if sess.track else "General"
            subj_name = f" / {sess.subject.name}" if sess.subject else ""
            topic_notes = sess.topic.title if sess.topic else ""
            if sess.notes:
                topic_notes = f"{topic_notes} — {sess.notes.strip()}" if topic_notes else sess.notes.strip()
            table_data.append(
                [
                    sess.started_at.strftime("%Y-%m-%d\n%H:%M"),
                    Paragraph(xml_escape(f"{track_name}{subj_name}"), cell_style),
                    Paragraph(xml_escape(topic_notes or "—"), cell_style),
                    sess.mode.capitalize(),
                    format_duration_hm(sess.actual_duration_seconds),
                    f"{sess.focus_rating}/5" if sess.focus_rating else "—",
                ]
            )

        table = Table(
            table_data,
            colWidths=[24 * mm, 44 * mm, 64 * mm, 19 * mm, 18 * mm, 13 * mm],
            repeatRows=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3A405A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#FAF9F7")],
                    ),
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
