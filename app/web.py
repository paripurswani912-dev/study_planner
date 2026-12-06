"""Web shell routes serving the Two-Pattern PWA interface and auth pages."""

from __future__ import annotations

import os

from flask import Blueprint, current_app, render_template, send_from_directory

web_bp = Blueprint("web", __name__)

WORKSPACE_META = {
    "gate": {
        "title": "GATE Manager",
        "nav_key": "gate",
        "panel_heading": "GATE Subjects & Rotation",
        "subtitle": "Daily Math Anchor + Rotating Subject • Independent Concept & PYQ Tracking",
        "sample_items": [
            {"id": "overview", "label": "Overview & Math Anchor", "meta": "Phase 2"},
            {"id": "math", "label": "Engineering & Discrete Math", "meta": "Daily Anchor"},
            {"id": "os", "label": "Operating Systems", "meta": "Concept / PYQ"},
            {"id": "algo", "label": "Algorithms & Data Structures", "meta": "Concept / PYQ"},
            {"id": "dbms", "label": "DBMS", "meta": "Concept / PYQ"},
        ],
    },
    "college": {
        "title": "College Manager",
        "nav_key": "college",
        "panel_heading": "Semesters & Courses",
        "subtitle": "Syllabus Units, Credits, Assignments & Examination Deadlines",
        "sample_items": [
            {"id": "deadlines", "label": "Upcoming Exams & Assignments", "meta": "Phase 2"},
            {"id": "courses", "label": "Active Semester Courses", "meta": "Credits & Units"},
        ],
    },
    "ai": {
        "title": "AI Learning Manager",
        "nav_key": "ai",
        "panel_heading": "AI Domains & Projects",
        "subtitle": "Foundations, Deep Learning, LLMs & Agents, Projects & Papers",
        "sample_items": [
            {"id": "foundations", "label": "Math & ML Foundations", "meta": "Concepts"},
            {"id": "llms", "label": "LLMs & Agent Systems", "meta": "Concepts & Labs"},
            {"id": "projects", "label": "Projects & Benchmarks", "meta": "Portfolio"},
        ],
    },
    "internship": {
        "title": "Internship Prep",
        "nav_key": "internship",
        "panel_heading": "Prep Categories",
        "subtitle": "DSA & Coding, Core CS, System Design, Resume, OAs & Interviews",
        "sample_items": [
            {"id": "dsa", "label": "DSA & Problem Solving", "meta": "Practice"},
            {"id": "core", "label": "Core CS Fundamentals", "meta": "Concepts"},
            {"id": "sysdesign", "label": "System Design", "meta": "Architecture"},
            {"id": "interviews", "label": "OAs & Mock Interviews", "meta": "Assessments"},
        ],
    },
    "revisions": {
        "title": "Revision Manager",
        "nav_key": "revisions",
        "panel_heading": "Revision Queues",
        "subtitle": "User-Controlled Revision Dates, Weak Topics & Revision History",
        "sample_items": [
            {"id": "due", "label": "Due & Overdue Revisions", "meta": "Phase 4"},
            {"id": "weak", "label": "Weak-Topic Focus Queue", "meta": "Flagged"},
            {"id": "history", "label": "Completed Revision Logs", "meta": "History"},
        ],
    },
    "resources": {
        "title": "Resource Library",
        "nav_key": "resources",
        "panel_heading": "Folders & Resource Types",
        "subtitle": "Notes, Links, PDFs & Documents (Persistent Object Storage)",
        "sample_items": [
            {"id": "all", "label": "All Saved Resources", "meta": "Phase 5"},
            {"id": "notes", "label": "Markdown Study Notes", "meta": "Notes"},
            {"id": "pdfs", "label": "PDFs & Documents", "meta": "Uploads"},
        ],
    },
}


@web_bp.get("/")
@web_bp.get("/dashboard")
def dashboard_page():
    """Render Pattern 1: Analytics Dashboard shell."""
    return render_template("dashboard.html", active_nav="dashboard", page_title="Dashboard")


@web_bp.get("/workspace/<string:track_key>")
def workspace_page(track_key: str):
    """Render Pattern 2: OneNote-inspired Three-Panel Workspace shell."""
    meta = WORKSPACE_META.get(track_key)
    if not meta:
        meta = WORKSPACE_META["gate"]
    return render_template(
        "workspace.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        workspace=meta,
    )


@web_bp.get("/revisions")
def revisions_page():
    """Render Revision Manager three-panel shell."""
    meta = WORKSPACE_META["revisions"]
    return render_template(
        "workspace.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        workspace=meta,
    )


@web_bp.get("/resources")
def resources_page():
    """Render Resource Library three-panel shell."""
    meta = WORKSPACE_META["resources"]
    return render_template(
        "workspace.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        workspace=meta,
    )


@web_bp.get("/planner")
def planner_page():
    return render_template(
        "module_stub.html",
        active_nav="planner",
        page_title="Daily Planner",
        phase_label="Phase 3",
        description="Day Profiles (Vacation, College, Weekend, Internship, Examination), editable study patterns, fixed commitments vs. flexible windows, and evening reflections.",
    )


@web_bp.get("/calendar")
def calendar_page():
    return render_template(
        "module_stub.html",
        active_nav="calendar",
        page_title="Calendar",
        phase_label="Phase 3",
        description="FullCalendar view separating time-blocked schedule intervals from unscheduled task deadlines, exams, and user-scheduled revision dates.",
    )


@web_bp.get("/tasks")
def tasks_page():
    return render_template(
        "module_stub.html",
        active_nav="tasks",
        page_title="Tasks & To-Do",
        phase_label="Phase 3",
        description="Unscheduled task backlog with energy levels (High/Medium/Low), priority filters, direct time-block scheduling, and PDF/TXT export.",
    )


@web_bp.get("/timer")
def timer_page():
    return render_template(
        "module_stub.html",
        active_nav="timer",
        page_title="Study Tracker",
        phase_label="Phase 4",
        description="Server-persisted Stopwatch & Countdown study timer synchronized across laptop and mobile.",
    )


@web_bp.get("/analytics")
def analytics_page():
    return render_template(
        "module_stub.html",
        active_nav="analytics",
        page_title="Progress Analytics",
        phase_label="Phase 5",
        description="Planned vs. Actual study-time comparisons, track breakdowns, GATE mock accuracy trends, and weak-topic insights.",
    )


@web_bp.get("/history")
def history_page():
    return render_template(
        "module_stub.html",
        active_nav="history",
        page_title="Study History",
        phase_label="Phase 4",
        description="Chronological study session log with filters, focus ratings, and ReportLab PDF summary export.",
    )


@web_bp.get("/login")
def login_page():
    return render_template(
        "login.html",
        allow_registration=bool(current_app.config.get("ALLOW_REGISTRATION", False)),
    )


@web_bp.get("/register")
def register_page():
    return render_template(
        "register.html",
        allow_registration=bool(current_app.config.get("ALLOW_REGISTRATION", False)),
    )


@web_bp.get("/manifest.json")
def pwa_manifest():
    """Serve PWA manifest from root scope."""
    static_dir = os.path.join(current_app.root_path, "static")
    return send_from_directory(
        static_dir, "manifest.json", mimetype="application/manifest+json"
    )


@web_bp.get("/sw.js")
def service_worker():
    """Serve Service Worker with root scope permission."""
    static_dir = os.path.join(current_app.root_path, "static")
    response = send_from_directory(
        static_dir, "sw.js", mimetype="application/javascript"
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response
