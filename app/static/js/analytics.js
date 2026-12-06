/* Study Planner — Phase 5 Progress Analytics Page (Chart.js) */
(function () {
  const pvaCanvas = document.getElementById("an-pva-chart");
  if (!pvaCanvas) return;

  const errEl = document.getElementById("analytics-error");
  const rangeSelect = document.getElementById("an-range-select");
  const charts = {};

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

  function makeChart(key, canvasId, config) {
    if (!window.Chart) return;
    if (charts[key]) charts[key].destroy();
    const ctx = document.getElementById(canvasId).getContext("2d");
    charts[key] = new window.Chart(ctx, config);
  }

  function renderWeakTopics(topics) {
    const wrap = document.getElementById("an-weak-topics");
    if (topics.length === 0) {
      wrap.innerHTML = `<p style="color:var(--text-secondary);">No weak topics flagged right now.</p>`;
      return;
    }
    wrap.innerHTML = `
      <div class="topic-table-wrap">
        <table class="topic-table">
          <thead>
            <tr>
              <th>Topic</th>
              <th>Subject</th>
              <th>Track</th>
              <th>Concept / PYQ</th>
              <th>Revision</th>
              <th>Confidence</th>
            </tr>
          </thead>
          <tbody>
            ${topics
              .map(
                (t) => `
              <tr>
                <td><strong>${esc(t.title)}</strong></td>
                <td>${esc(t.subject_name)}</td>
                <td><span class="pill pill-neutral">${esc(t.track_slug)}</span></td>
                <td><span class="pill pill-blue">${esc(t.concept_status)}</span> <span class="pill pill-petal">${esc(t.pyq_status)}</span></td>
                <td>${esc(t.revision_status)} ${t.next_revision_date ? `(${esc(t.next_revision_date)})` : ""}</td>
                <td class="mono">${esc(t.confidence_level)}/5</td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  async function loadAnalytics() {
    showError("");
    try {
      const resp = await window.StudyAuth.apiFetch(
        `/api/v1/analytics/overview?days=${encodeURIComponent(rangeSelect.value)}`
      );
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || "Failed to load analytics.");

      const totals = data.totals || {};
      document.getElementById("an-planned").textContent = `${totals.planned_hours || 0}h`;
      document.getElementById("an-actual").textContent = `${totals.actual_hours || 0}h`;
      document.getElementById("an-adherence").textContent = `${totals.adherence_pct || 0}%`;
      document.getElementById("an-sessions").textContent = String(totals.session_count || 0);

      const daily = data.daily_series || [];
      makeChart("pva", "an-pva-chart", {
        type: "bar",
        data: {
          labels: daily.map((d) => d.label),
          datasets: [
            { label: "Planned (h)", data: daily.map((d) => d.planned_hours), backgroundColor: "#AEC5EB", borderRadius: 4 },
            { label: "Actual (h)", data: daily.map((d) => d.actual_hours), backgroundColor: "#3A405A", borderRadius: 4 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
          scales: { y: { beginAtZero: true } },
        },
      });

      const tracks = data.by_track || [];
      makeChart("track", "an-track-chart", {
        type: "doughnut",
        data: {
          labels: tracks.map((t) => `${t.name} (${t.actual_hours}h)`),
          datasets: [
            {
              data: tracks.some((t) => t.actual_hours > 0) ? tracks.map((t) => t.actual_hours) : tracks.map(() => 1),
              backgroundColor: tracks.map((t) => t.color),
              borderColor: "#FFFFFF",
              borderWidth: 2,
            },
          ],
        },
        options: { responsive: true, maintainAspectRatio: false, cutout: "60%", plugins: { legend: { position: "bottom" } } },
      });

      const subjects = data.by_subject || [];
      makeChart("subj", "an-subject-chart", {
        type: "bar",
        data: {
          labels: subjects.length ? subjects.map((s) => s.subject_name) : ["No subject sessions yet"],
          datasets: [
            {
              label: "Actual Hours",
              data: subjects.length ? subjects.map((s) => s.actual_hours) : [0],
              backgroundColor: subjects.length ? subjects.map((s) => s.track_color) : ["#AEC5EB"],
              borderRadius: 4,
            },
          ],
        },
        options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
      });

      const mocks = data.gate_mocks || [];
      makeChart("mock", "an-mock-chart", {
        type: "line",
        data: {
          labels: mocks.length ? mocks.map((m) => m.title) : ["No completed GATE mocks yet"],
          datasets: [
            {
              label: "Accuracy %",
              data: mocks.length ? mocks.map((m) => m.accuracy_pct ?? 0) : [0],
              borderColor: "#3A405A",
              backgroundColor: "rgba(233, 175, 163, 0.35)",
              fill: true,
              tension: 0.25,
            },
          ],
        },
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { min: 0, max: 100 } } },
      });

      renderWeakTopics(data.weak_topics || []);
    } catch (err) {
      showError(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;
    rangeSelect.addEventListener("change", () => loadAnalytics());
    await loadAnalytics();
  });
})();
