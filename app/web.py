"""Web shell routes serving the Two-Pattern PWA interface and auth pages."""

from __future__ import annotations

import os

from flask import Blueprint, current_app, render_template, send_from_directory

web_bp = Blueprint("web", __name__)

WORKSPACE_META = {
    "gate": {
        "track_slug": "gate",
        "title": "GATE Manager",
        "nav_key": "gate",
        "panel_heading": "GATE Subjects",
        "item_noun": "Subject",
        "overview_label": "Overview & Math Anchor",
        "subtitle": "Daily Mathematics Anchor + Rotating Subject • Independent Concept & PYQ Tracking",
        "assessment_types": [
            {"value": "gate_mock", "label": "GATE Mock Test"},
            {"value": "gate_pyq_test", "label": "GATE PYQ Set / Test"},
        ],
    },
    "college": {
        "track_slug": "college",
        "title": "College Manager",
        "nav_key": "college",
        "panel_heading": "Semesters & Courses",
        "item_noun": "Course",
        "overview_label": "All Exams & Assignments",
        "subtitle": "Syllabus Units, Credits, Assignments & Examination Deadlines",
        "assessment_types": [
            {"value": "college_assignment", "label": "Assignment / Lab"},
            {"value": "college_exam", "label": "Examination / Quiz"},
        ],
    },
    "ai": {
        "track_slug": "ai_learning",
        "title": "AI Learning Manager",
        "nav_key": "ai",
        "panel_heading": "AI Domains",
        "item_noun": "Domain",
        "overview_label": "Projects & Milestones",
        "subtitle": "Foundations, Deep Learning, LLMs & Agents, Projects & Papers",
        "assessment_types": [
            {"value": "ai_project", "label": "AI Project / Experiment"},
        ],
    },
    "internship": {
        "track_slug": "internship_prep",
        "title": "Internship Prep",
        "nav_key": "internship",
        "panel_heading": "Prep Categories",
        "item_noun": "Category",
        "overview_label": "OAs & Mock Interviews",
        "subtitle": "DSA & Coding, Core CS, System Design, Resume, OAs & Interviews",
        "assessment_types": [
            {"value": "internship_oa", "label": "Online Assessment (OA)"},
            {"value": "internship_interview", "label": "Mock / Live Interview"},
        ],
    },
    "revisions": {
        "track_slug": "revisions",
        "title": "Revision Manager",
        "nav_key": "revisions",
        "panel_heading": "Revision Queues",
        "item_noun": "Queue",
        "overview_label": "Due & Scheduled Revisions",
        "subtitle": "User-Controlled Revision Dates, Weak Topics & Revision History (Phase 4)",
        "assessment_types": [],
    },
    "resources": {
        "track_slug": "resources",
        "title": "Resource Library",
        "nav_key": "resources",
        "panel_heading": "Resource Folders",
        "item_noun": "Folder",
        "overview_label": "All Saved Resources",
        "subtitle": "Notes, Links, PDFs & Documents (Phase 5)",
        "assessment_types": [],
    },
}


@web_bp.get("/")
@web_bp.get("/dashboard")
def dashboard_page():
    """Render Pattern 1: Analytics Dashboard shell."""
    return render_template("dashboard.html", active_nav="dashboard", page_title="Dashboard")


@web_bp.get("/workspace/<string:track_key>")
def workspace_page(track_key: str):
    """Render Pattern 2: OneNote-inspired Three-Panel Workspace."""
    meta = WORKSPACE_META.get(track_key, WORKSPACE_META["gate"])
    return render_template(
        "workspace.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        workspace=meta,
    )


@web_bp.get("/revisions")
def revisions_page():
    meta = WORKSPACE_META["revisions"]
    return render_template(
        "module_stub.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        phase_label="Phase 4",
        description=meta["subtitle"],
    )


@web_bp.get("/resources")
def resources_page():
    meta = WORKSPACE_META["resources"]
    return render_template(
        "module_stub.html",
        active_nav=meta["nav_key"],
        page_title=meta["title"],
        phase_label="Phase 5",
        description=meta["subtitle"],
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
