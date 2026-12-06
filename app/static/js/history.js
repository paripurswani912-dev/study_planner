/* Study Planner — Phase 4 Study History Log & PDF/TXT Summary Export */
(function () {
  const tableWrap = document.getElementById("history-table-wrap");
  if (!tableWrap) return;

  const errEl = document.getElementById("history-error");
  const fromInput = document.getElementById("hist-from");
  const toInput = document.getElementById("hist-to");
  const trackSelect = document.getElementById("hist-track");
  const modeSelect = document.getElementById("hist-mode");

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

  function formatDuration(secs) {
    const mins = Math.max(0, Math.floor((secs || 0) / 60));
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return `${h}h ${String(m).padStart(2, "0")}m`;
  }

  function buildParams() {
    const p = new URLSearchParams();
    if (fromInput.value) p.set("from", fromInput.value);
    if (toInput.value) p.set("to", toInput.value);
    if (trackSelect.value) p.set("track_slug", trackSelect.value);
    if (modeSelect.value) p.set("mode", modeSelect.value);
    return p;
  }

  async function apiJson(url, options = {}) {
    showError("");
    const resp = await window.StudyAuth.apiFetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  async function loadHistory() {
    try {
      const qs = buildParams().toString();
      const data = await apiJson(`/api/v1/sessions${qs ? `?${qs}` : ""}`);
      const summary = data.summary || {};
      document.getElementById("hist-count").textContent = String(summary.session_count || 0);
      document.getElementById("hist-hours").textContent = formatDuration(summary.total_seconds || 0);
      document.getElementById("hist-focus").textContent =
        summary.avg_focus_rating !== null && summary.avg_focus_rating !== undefined
          ? `${summary.avg_focus_rating} / 5`
          : "—";

      const byTrack = summary.by_track_seconds || {};
      const sortedTracks = Object.entries(byTrack).sort((a, b) => b[1] - a[1]);
      if (sortedTracks.length > 0) {
        document.getElementById("hist-top-track").textContent = sortedTracks[0][0];
        document.getElementById("hist-track-meta").textContent = formatDuration(sortedTracks[0][1]);
      } else {
        document.getElementById("hist-top-track").textContent = "—";
        document.getElementById("hist-track-meta").textContent = "No sessions yet";
      }

      renderTable(data.sessions || []);
    } catch (err) {
      showError(err.message);
    }
  }

  function renderTable(sessions) {
    if (sessions.length === 0) {
      tableWrap.innerHTML = `<p style="color:var(--text-secondary);">No recorded sessions match your filters. Start a timer in <a href="/timer" style="text-decoration:underline;">Study Tracker</a>.</p>`;
      return;
    }
    tableWrap.innerHTML = `
      <div class="topic-table-wrap">
        <table class="topic-table">
          <thead>
            <tr>
              <th>Started</th>
              <th>Track / Subject / Topic</th>
              <th>Mode</th>
              <th>Status</th>
              <th>Duration</th>
              <th>Focus</th>
              <th>Notes</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            ${sessions
              .map(
                (s) => `
              <tr data-id="${esc(s.id)}">
                <td class="mono">${esc(window.StudyTime.formatLocalDateTime(s.started_at))}</td>
                <td>
                  <span class="pill pill-neutral">${esc(s.track_name || "General")}</span>
                  ${s.subject_name ? `<strong> ${esc(s.subject_name)}</strong>` : ""}
                  ${s.topic_title ? `<div class="card-subtitle">${esc(s.topic_title)}</div>` : ""}
                </td>
                <td><span class="pill pill-blue">${esc(s.mode)}</span></td>
                <td><span class="pill ${s.status === "completed" ? "pill-petal" : "pill-blush"}">${esc(s.status)}</span></td>
                <td class="mono"><strong>${formatDuration(s.actual_duration_seconds)}</strong></td>
                <td class="mono">${s.focus_rating ? `${s.focus_rating}/5` : "—"}</td>
                <td>${esc(s.notes || "—")}</td>
                <td><button type="button" class="btn btn-sm btn-danger-soft js-del-sess">Del</button></td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    tableWrap.querySelectorAll(".js-del-sess").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const id = e.target.closest("tr").dataset.id;
        try {
          await apiJson(`/api/v1/sessions/${id}`, { method: "DELETE" });
          await loadHistory();
        } catch (err) {
          showError(err.message);
        }
      });
    });
  }

  async function downloadExport(fmt) {
    try {
      const params = buildParams();
      params.set("format", fmt);
      const resp = await window.StudyAuth.apiFetch(`/api/v1/sessions/export?${params.toString()}`);
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error || "Export failed.");
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fmt === "pdf" ? "study_history_summary.pdf" : "study_history_summary.txt";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    [fromInput, toInput, trackSelect, modeSelect].forEach((el) => {
      el.addEventListener("change", () => loadHistory());
    });
    document.getElementById("hist-clear-btn").addEventListener("click", () => {
      fromInput.value = "";
      toInput.value = "";
      trackSelect.value = "";
      modeSelect.value = "";
      loadHistory();
    });
    document.getElementById("hist-export-txt").addEventListener("click", () => downloadExport("txt"));
    document.getElementById("hist-export-pdf").addEventListener("click", () => downloadExport("pdf"));

    await loadHistory();
  });
})();
