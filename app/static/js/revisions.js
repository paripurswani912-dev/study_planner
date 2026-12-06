/* Study Planner — Phase 4 User-Controlled Revision Manager (OneNote 3-Panel) */
(function () {
  const shellEl = document.getElementById("workspace-shell");
  const mainListEl = document.getElementById("rev-main-list");
  if (!shellEl || !mainListEl) return;

  const errEl = document.getElementById("rev-error");
  const trackFilter = document.getElementById("rev-track-filter");
  const queueHeading = document.getElementById("rev-queue-heading");
  const logCard = document.getElementById("log-revision-card");

  const QUEUE_TITLES = {
    due_today: "Due Today",
    overdue: "Overdue Revisions",
    upcoming: "Upcoming Scheduled Revisions",
    weak_topics: "Weak Topics Queue",
    all_topics: "All Syllabus Topics",
    logs: "Revision History Log",
  };

  let activeQueue = "due_today";
  let payload = null;
  let usedSm2Helper = false;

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

  async function apiJson(url, options = {}) {
    showError("");
    const resp = await window.StudyAuth.apiFetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  async function loadQueue() {
    try {
      const qs = trackFilter.value ? `?track_slug=${encodeURIComponent(trackFilter.value)}` : "";
      payload = await apiJson(`/api/v1/revisions/queue${qs}`);
      const s = payload.summary || {};
      document.getElementById("cnt-due-today").textContent = String(s.due_today_count || 0);
      document.getElementById("cnt-overdue").textContent = String(s.overdue_count || 0);
      document.getElementById("cnt-upcoming").textContent = String(s.upcoming_count || 0);
      document.getElementById("cnt-weak").textContent = String(s.weak_count || 0);
      document.getElementById("cnt-all").textContent = String((payload.all_topics || []).length);
      document.getElementById("cnt-logs").textContent = String((payload.recent_logs || []).length);
      renderQueue();
    } catch (err) {
      showError(err.message);
    }
  }

  function openLogPanel(topic) {
    usedSm2Helper = false;
    document.getElementById("sm2-hint").textContent = "";
    document.getElementById("log-rev-topic-id").value = topic.id;
    document.getElementById("log-rev-topic-title").textContent = `${topic.subject_name || ""} — ${topic.title}`;
    document.getElementById("log-rev-confidence").value = String(topic.confidence_level ?? 3);
    document.getElementById("log-rev-weak").checked = Boolean(topic.is_weak);
    document.getElementById("log-rev-next-date").value = topic.next_revision_date || "";
    document.getElementById("log-rev-notes").value = "";
    logCard.classList.remove("hidden");
  }

  function renderQueue() {
    if (!payload) return;
    queueHeading.textContent = QUEUE_TITLES[activeQueue] || "Revisions";

    if (activeQueue === "logs") {
      const logs = payload.recent_logs || [];
      if (logs.length === 0) {
        mainListEl.innerHTML = `<p style="color:var(--text-secondary);">No revisions logged yet.</p>`;
        return;
      }
      mainListEl.innerHTML = `
        <div class="topic-table-wrap">
          <table class="topic-table">
            <thead>
              <tr>
                <th>Reviewed (UTC)</th>
                <th>Subject / Topic</th>
                <th>Confidence</th>
                <th>Next Scheduled</th>
                <th>Duration</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              ${logs
                .map(
                  (l) => `
                <tr>
                  <td class="mono">${esc(l.reviewed_at.slice(0, 16).replace("T", " "))}</td>
                  <td><strong>${esc(l.topic_title)}</strong><div class="card-subtitle">${esc(l.subject_name)}</div></td>
                  <td class="mono">${l.confidence_after !== null ? `${l.confidence_after}/5` : "—"}</td>
                  <td class="mono">${esc(l.next_revision_date_set || "Done / None")}</td>
                  <td class="mono">${l.duration_seconds ? `${Math.round(l.duration_seconds / 60)}m` : "—"}</td>
                  <td>${esc(l.notes || "—")}</td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
      return;
    }

    const items = payload[activeQueue] || [];
    if (items.length === 0) {
      mainListEl.innerHTML = `<p style="color:var(--text-secondary);">No topics currently in "${esc(QUEUE_TITLES[activeQueue])}". Manage topics inside <a href="/workspace/gate" style="text-decoration:underline;">GATE</a> or other tracks.</p>`;
      return;
    }

    mainListEl.innerHTML = `
      <div class="topic-table-wrap">
        <table class="topic-table">
          <thead>
            <tr>
              <th>Topic</th>
              <th>Concept / PYQ</th>
              <th>Revision Status</th>
              <th>Next Date</th>
              <th>Confidence</th>
              <th>Count</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (t) => `
              <tr data-topic-id="${esc(t.id)}">
                <td>
                  <strong>${esc(t.title)}</strong>
                  <div class="card-subtitle">${esc(t.track_name || "")} • ${esc(t.subject_name || "")} ${t.is_weak ? `<span class="pill pill-blush">Weak</span>` : ""}</div>
                </td>
                <td>
                  <span class="pill pill-blue">C: ${esc(t.concept_status)}</span>
                  <span class="pill pill-petal">P: ${esc(t.pyq_status)}</span>
                </td>
                <td><span class="pill ${t.revision_status === "due" ? "pill-blush" : "pill-neutral"}">${esc(t.revision_status)}</span></td>
                <td class="mono">${esc(t.next_revision_date || "—")}</td>
                <td class="mono">${esc(t.confidence_level)}/5</td>
                <td class="mono">${esc(t.revision_count)}x</td>
                <td><button type="button" class="btn btn-primary btn-sm js-open-log">Log Revision</button></td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    mainListEl.querySelectorAll(".js-open-log").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const tid = e.target.closest("tr").dataset.topicId;
        const topic = items.find((item) => item.id === tid);
        if (topic) openLogPanel(topic);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    document.querySelectorAll("#rev-queue-list .mid-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#rev-queue-list .mid-item").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeQueue = btn.dataset.queue;
        shellEl.classList.add("mobile-detail-open");
        renderQueue();
      });
    });

    document.getElementById("rev-mobile-back").addEventListener("click", () => {
      shellEl.classList.remove("mobile-detail-open");
    });

    trackFilter.addEventListener("change", () => loadQueue());
    document.getElementById("log-rev-cancel").addEventListener("click", () => logCard.classList.add("hidden"));

    document.querySelectorAll(".js-rev-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        usedSm2Helper = false;
        document.getElementById("sm2-hint").textContent = "";
        const dateEl = document.getElementById("log-rev-next-date");
        if (btn.dataset.days === "clear") {
          dateEl.value = "";
          return;
        }
        const d = new Date();
        d.setDate(d.getDate() + Number(btn.dataset.days));
        dateEl.value = window.StudyTime.localDateISO(d);
      });
    });

    document.getElementById("suggest-sm2-btn").addEventListener("click", async () => {
      const topicId = document.getElementById("log-rev-topic-id").value;
      const quality = Number(document.getElementById("log-rev-confidence").value || 3);
      try {
        const res = await apiJson("/api/v1/revisions/sm2-preview", {
          method: "POST",
          body: JSON.stringify({ topic_id: topicId, quality }),
        });
        const p = res.preview;
        document.getElementById("log-rev-next-date").value = p.suggested_next_date;
        document.getElementById("sm2-hint").textContent = `SM-2: ${p.interval_days}d (EF ${p.ease_factor})`;
        usedSm2Helper = true;
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("log-revision-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const nextDate = document.getElementById("log-rev-next-date").value || null;
        const conf = Number(document.getElementById("log-rev-confidence").value);
        await apiJson("/api/v1/revisions/log", {
          method: "POST",
          body: JSON.stringify({
            topic_id: document.getElementById("log-rev-topic-id").value,
            next_revision_date_set: nextDate,
            confidence_after: conf,
            duration_minutes: Number(document.getElementById("log-rev-duration").value || 25),
            is_weak: document.getElementById("log-rev-weak").checked,
            notes: document.getElementById("log-rev-notes").value.trim() || null,
            use_sm2: usedSm2Helper,
            quality: conf,
          }),
        });
        usedSm2Helper = false;
        logCard.classList.add("hidden");
        await loadQueue();
      } catch (err) {
        showError(err.message);
      }
    });

    await loadQueue();
  });
})();
