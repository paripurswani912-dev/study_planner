/* Study Planner — Phase 5 Live Analytics Dashboard (Pattern 1 + Chart.js) */
(function () {
  const barCanvas = document.getElementById("dash-planned-actual-chart");
  if (!barCanvas) return;

  const errEl = document.getElementById("dash-error");
  let barChart = null;
  let donutChart = null;
  let activeTimer = null;
  let syncedAtMs = Date.now();

  const PROFILE_LABELS = {
    college: "College Day",
    vacation: "Vacation Day",
    weekend: "Weekend",
    internship: "Internship Day",
    examination: "Examination Day",
  };

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showError(msg) {
    errEl.textContent = msg || "";
    errEl.classList.toggle("visible", Boolean(msg));
  }

  function formatHHMMSS(totalSeconds) {
    const secs = Math.max(0, Math.floor(totalSeconds || 0));
    const h = String(Math.floor(secs / 3600)).padStart(2, "0");
    const m = String(Math.floor((secs % 3600) / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function tickQuickTimer() {
    const clockEl = document.getElementById("dash-timer-clock");
    if (!clockEl) return;
    if (!activeTimer) {
      clockEl.textContent = "00:00:00";
      return;
    }
    const drift =
      activeTimer.status === "running"
        ? Math.max(0, Math.floor((Date.now() - syncedAtMs) / 1000))
        : 0;
    const elapsed = (activeTimer.effective_elapsed_seconds || 0) + drift;
    const secs =
      activeTimer.mode === "countdown" && activeTimer.planned_duration_seconds
        ? Math.max(0, activeTimer.planned_duration_seconds - elapsed)
        : elapsed;
    clockEl.textContent = formatHHMMSS(secs);
  }

  function renderCharts(data) {
    if (!window.Chart) return;
    const weekly = data.weekly_planned_vs_actual || [];

    if (barChart) barChart.destroy();
    barChart = new window.Chart(barCanvas.getContext("2d"), {
      type: "bar",
      data: {
        labels: weekly.map((w) => w.label),
        datasets: [
          {
            label: "Planned (h)",
            data: weekly.map((w) => w.planned_hours),
            backgroundColor: "#AEC5EB",
            borderRadius: 4,
          },
          {
            label: "Actual (h)",
            data: weekly.map((w) => w.actual_hours),
            backgroundColor: "#3A405A",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { color: "#1F2433" } } },
        scales: {
          x: { ticks: { color: "#685044" }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { color: "#685044" }, grid: { color: "#F4F2EE" } },
        },
      },
    });

    const donutCanvas = document.getElementById("dash-track-donut-chart");
    const dist = (data.track_distribution || []).filter((t) => t.actual_hours > 0);
    const hasHours = dist.length > 0;
    const series = hasHours
      ? dist
      : (data.track_distribution || []).map((t) => Object.assign({}, t, { actual_hours: 1 }));

    if (donutChart) donutChart.destroy();
    donutChart = new window.Chart(donutCanvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: series.map((s) => (hasHours ? `${s.name} (${s.actual_hours}h)` : `${s.name} (0h)`)),
        datasets: [
          {
            data: series.map((s) => s.actual_hours),
            backgroundColor: series.map((s) => s.color),
            borderColor: "#FFFFFF",
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: { legend: { position: "bottom", labels: { color: "#1F2433", boxWidth: 12 } } },
      },
    });
  }

  function renderDashboard(data) {
    const profilePill = document.querySelector(".profile-pill");
    if (profilePill) {
      profilePill.textContent = `Profile: ${PROFILE_LABELS[data.day_profile] || data.day_profile}`;
    }

    const goalHours = ((data.daily_goal_minutes || 240) / 60).toFixed(1);
    const actualHours = ((data.today_actual_seconds || 0) / 3600).toFixed(1);
    const plannedHours = ((data.today_planned_minutes || 0) / 60).toFixed(1);
    const goalPct = data.daily_goal_minutes
      ? Math.round(((data.today_actual_seconds || 0) / (data.daily_goal_minutes * 60)) * 100)
      : 0;

    document.getElementById("card-today-value").textContent = `${actualHours}h / ${goalHours}h`;
    document.getElementById("card-today-meta").textContent = `${plannedHours}h planned • ${goalPct}% of daily goal`;

    const tSum = data.tasks_summary || {};
    document.getElementById("card-tasks-value").textContent = `${tSum.pending_count || 0} Pending`;
    document.getElementById("card-tasks-meta").innerHTML = `<span class="pill ${tSum.overdue_count ? "pill-blush" : "pill-neutral"}">${tSum.overdue_count || 0} Overdue</span> Unscheduled backlog`;

    const deadlines = data.deadlines || [];
    if (deadlines.length > 0) {
      document.getElementById("card-deadline-value").textContent = deadlines[0].title;
      document.getElementById("card-deadline-meta").innerHTML = `<span class="pill pill-petal">${esc(deadlines[0].local_due_date || window.StudyTime.formatLocalDate(deadlines[0].due_at))}</span> ${esc(deadlines[0].track_slug || "general")}`;
    } else {
      document.getElementById("card-deadline-value").textContent = "None Upcoming";
      document.getElementById("card-deadline-meta").innerHTML = `<span class="pill pill-petal">All clear</span>`;
    }

    const rSum = data.revisions_summary || {};
    document.getElementById("card-rev-value").textContent = `${rSum.due_count || 0} Due`;
    document.getElementById("card-rev-meta").textContent = `${rSum.weak_count || 0} weak flagged • ${rSum.overdue_count || 0} overdue`;

    const rot = data.gate_rotation || {};
    const anchorName = rot.anchor_subject ? rot.anchor_subject.name : "Mathematics (configure in GATE)";
    const curName = rot.current_subject ? rot.current_subject.name : "None set";
    document.getElementById("dash-gate-anchor").innerHTML = `<strong>Math Anchor:</strong> ${esc(anchorName)} (${esc(rot.anchor_daily_minutes || 60)}m) • <strong>Rotating:</strong> ${esc(curName)}`;

    const schedEl = document.getElementById("dash-today-schedule");
    const blocks = data.today_schedule || [];
    if (blocks.length === 0) {
      schedEl.innerHTML = `<p style="color:var(--text-secondary);">No time blocks scheduled today.</p>`;
    } else {
      schedEl.innerHTML = blocks
        .slice(0, 5)
        .map(
          (b) => `
          <div class="schedule-row">
            <span><strong class="mono">${esc(window.StudyTime.formatLocalTime(b.start_at))}</strong> ${esc(b.title)}</span>
            <span class="pill ${b.status === "completed" ? "pill-blue" : b.block_kind === "flexible_window" ? "pill-petal" : "pill-neutral"}">${esc(b.status)}</span>
          </div>
        `
        )
        .join("");
    }

    const tasksEl = document.getElementById("dash-pending-tasks");
    const pendingItems = tSum.items || [];
    if (pendingItems.length === 0) {
      tasksEl.innerHTML = `<p style="color:var(--text-secondary);">No pending tasks in your backlog.</p>`;
    } else {
      tasksEl.innerHTML = pendingItems
        .map(
          (t) => `
          <div class="task-row">
            <div>
              <strong>${esc(t.title)}</strong>
              <div class="card-subtitle">${esc(t.track_slug || "general")} • ${esc(t.energy_level)} energy ${t.due_at ? `• due ${esc(window.StudyTime.formatLocalDate(t.due_at))}` : ""}</div>
            </div>
            <span class="pill ${t.priority >= 3 ? "pill-blush" : "pill-petal"}">P${esc(t.priority)}</span>
          </div>
        `
        )
        .join("");
    }

    const deadlinesEl = document.getElementById("dash-deadlines-list");
    if (deadlines.length === 0) {
      deadlinesEl.innerHTML = `<p style="color:var(--text-secondary);">No upcoming exams or assignment deadlines.</p>`;
    } else {
      deadlinesEl.innerHTML = deadlines
        .slice(0, 4)
        .map(
          (d) => `
          <div class="task-row">
            <span>${esc(d.title)}</span>
            <span class="pill pill-petal mono">${esc(d.local_due_date || window.StudyTime.formatLocalDate(d.due_at))}</span>
          </div>
        `
        )
        .join("");
    }

    activeTimer = data.active_timer || null;
    syncedAtMs = Date.now();
    const timerMetaEl = document.getElementById("dash-timer-meta");
    if (activeTimer) {
      timerMetaEl.textContent = `${activeTimer.track_name || "Study"}${activeTimer.subject_name ? ` → ${activeTimer.subject_name}` : ""} (${activeTimer.status})`;
    } else {
      timerMetaEl.textContent = "No active timer running";
    }
    tickQuickTimer();
    renderCharts(data);
  }

  async function loadDashboard() {
    try {
      const resp = await window.StudyAuth.apiFetch("/api/v1/dashboard/summary");
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || "Failed to load dashboard.");
      renderDashboard(data);
    } catch (err) {
      showError(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;
    await loadDashboard();
    setInterval(tickQuickTimer, 1000);
  });
})();
