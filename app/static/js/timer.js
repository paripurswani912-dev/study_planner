/* Study Planner — Phase 4 Server-Synced Study Tracker (Stopwatch, Countdown & Manual) */
(function () {
  const clockEl = document.getElementById("timer-clock");
  if (!clockEl) return;

  const errEl = document.getElementById("timer-error");
  const statusBadgeEl = document.getElementById("timer-status-badge");
  const contextLabelEl = document.getElementById("timer-context-label");
  const metaLineEl = document.getElementById("timer-meta-line");
  const setupPanelEl = document.getElementById("timer-setup-panel");
  const activePanelEl = document.getElementById("timer-active-panel");

  const modeSelect = document.getElementById("tm-mode");
  const countdownWrap = document.getElementById("tm-countdown-wrap");
  const presetsRow = document.getElementById("tm-presets-row");
  const trackSelect = document.getElementById("tm-track");
  const subjectSelect = document.getElementById("tm-subject");
  const topicSelect = document.getElementById("tm-topic");
  const taskSelect = document.getElementById("tm-task");
  const blockSelect = document.getElementById("tm-block");

  const pauseBtn = document.getElementById("tm-pause-btn");
  const resumeBtn = document.getElementById("tm-resume-btn");
  const markBlockWrap = document.getElementById("tm-mark-block-wrap");
  const markTaskWrap = document.getElementById("tm-mark-task-wrap");

  const manTrackSelect = document.getElementById("man-track");
  const manSubjectSelect = document.getElementById("man-subject");
  const manSuccessEl = document.getElementById("manual-success");

  let activeSession = null;
  let syncedAtMs = Date.now();
  let tickInterval = null;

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

  function formatHHMMSS(totalSeconds) {
    const secs = Math.max(0, Math.floor(totalSeconds || 0));
    const h = String(Math.floor(secs / 3600)).padStart(2, "0");
    const m = String(Math.floor((secs % 3600) / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function updateClockTick() {
    if (!activeSession) {
      clockEl.textContent = "00:00:00";
      metaLineEl.textContent = "";
      return;
    }
    const drift =
      activeSession.status === "running"
        ? Math.max(0, Math.floor((Date.now() - syncedAtMs) / 1000))
        : 0;
    const elapsed = (activeSession.effective_elapsed_seconds || 0) + drift;
    if (activeSession.mode === "countdown" && activeSession.planned_duration_seconds) {
      const rem = Math.max(0, activeSession.planned_duration_seconds - elapsed);
      clockEl.textContent = formatHHMMSS(rem);
      metaLineEl.textContent = `Countdown • Elapsed ${formatHHMMSS(elapsed)} / ${formatHHMMSS(activeSession.planned_duration_seconds)}`;
    } else {
      clockEl.textContent = formatHHMMSS(elapsed);
      metaLineEl.textContent = `Stopwatch • Started ${window.StudyTime.formatLocalTime(activeSession.started_at)}`;
    }
  }

  function renderActiveState(sess) {
    activeSession = sess;
    syncedAtMs = Date.now();
    window.dispatchEvent(new CustomEvent("study-timer-changed"));

    if (!sess) {
      statusBadgeEl.textContent = "Idle";
      statusBadgeEl.className = "pill pill-neutral";
      contextLabelEl.textContent = "Select a track, subject, topic, or task below and start studying";
      setupPanelEl.classList.remove("hidden");
      activePanelEl.classList.add("hidden");
      updateClockTick();
      return;
    }

    setupPanelEl.classList.add("hidden");
    activePanelEl.classList.remove("hidden");

    const parts = [sess.track_name || "General"];
    if (sess.subject_name) parts.push(sess.subject_name);
    if (sess.topic_title) parts.push(sess.topic_title);
    if (sess.task_title) parts.push(`Task: ${sess.task_title}`);
    contextLabelEl.textContent = parts.join(" → ");

    if (sess.notes && !document.getElementById("tm-notes").value) {
      document.getElementById("tm-notes").value = sess.notes;
    }

    const isRunning = sess.status === "running";
    statusBadgeEl.textContent = isRunning ? "Running" : "Paused";
    statusBadgeEl.className = isRunning ? "pill pill-blush" : "pill pill-blue";
    pauseBtn.classList.toggle("hidden", !isRunning);
    resumeBtn.classList.toggle("hidden", isRunning);
    markBlockWrap.classList.toggle("hidden", !sess.schedule_block_id);
    markTaskWrap.classList.toggle("hidden", !sess.task_id);
    updateClockTick();
  }

  async function loadSubjects(trackSlug, targetSelect) {
    try {
      const data = await apiJson(`/api/v1/subjects?track_slug=${encodeURIComponent(trackSlug)}`);
      const subjects = data.subjects || [];
      targetSelect.innerHTML =
        `<option value="">-- Any Subject --</option>` +
        subjects.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
    } catch (_) {
      targetSelect.innerHTML = `<option value="">-- Any Subject --</option>`;
    }
  }

  async function loadTopics(subjectId) {
    if (!subjectId) {
      topicSelect.innerHTML = `<option value="">-- Any Topic --</option>`;
      return;
    }
    try {
      const data = await apiJson(`/api/v1/subjects/${subjectId}/topics`);
      const topics = data.topics || [];
      topicSelect.innerHTML =
        `<option value="">-- Any Topic --</option>` +
        topics.map((t) => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("");
    } catch (_) {
      topicSelect.innerHTML = `<option value="">-- Any Topic --</option>`;
    }
  }

  async function loadContextOptions() {
    const today = window.StudyTime.localDateISO();
    await Promise.all([
      loadSubjects(trackSelect.value, subjectSelect),
      loadSubjects(manTrackSelect.value, manSubjectSelect),
      apiJson("/api/v1/tasks?pending_only=true")
        .then((d) => {
          taskSelect.innerHTML =
            `<option value="">-- None --</option>` +
            (d.tasks || []).map((t) => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("");
        })
        .catch(() => {}),
      apiJson(`/api/v1/daily-plans/${today}`)
        .then((d) => {
          blockSelect.innerHTML =
            `<option value="">-- None --</option>` +
            (d.blocks || [])
              .filter((b) => b.status === "planned")
              .map((b) => `<option value="${esc(b.id)}">${esc(window.StudyTime.formatLocalTime(b.start_at))} ${esc(b.title)}</option>`)
              .join("");
        })
        .catch(() => {}),
    ]);
  }

  async function syncActive() {
    try {
      const data = await apiJson("/api/v1/sessions/active");
      renderActiveState(data.session || null);
    } catch (err) {
      showError(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    modeSelect.addEventListener("change", () => {
      const isCd = modeSelect.value === "countdown";
      countdownWrap.classList.toggle("hidden", !isCd);
      presetsRow.classList.toggle("hidden", !isCd);
    });

    document.querySelectorAll(".js-cd-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("tm-minutes").value = btn.dataset.mins;
      });
    });

    trackSelect.addEventListener("change", async () => {
      await loadSubjects(trackSelect.value, subjectSelect);
      await loadTopics("");
    });
    subjectSelect.addEventListener("change", () => loadTopics(subjectSelect.value));
    manTrackSelect.addEventListener("change", () => loadSubjects(manTrackSelect.value, manSubjectSelect));

    document.getElementById("tm-start-btn").addEventListener("click", async () => {
      try {
        const mode = modeSelect.value;
        const payload = {
          mode,
          track_slug: trackSelect.value,
          subject_id: subjectSelect.value || null,
          topic_id: topicSelect.value || null,
          task_id: taskSelect.value || null,
          schedule_block_id: blockSelect.value || null,
        };
        if (mode === "countdown") {
          payload.planned_minutes = Number(document.getElementById("tm-minutes").value || 45);
        }
        const data = await apiJson("/api/v1/sessions/start", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        renderActiveState(data.session);
      } catch (err) {
        showError(err.message);
        await syncActive();
      }
    });

    pauseBtn.addEventListener("click", async () => {
      if (!activeSession) return;
      try {
        const data = await apiJson(`/api/v1/sessions/${activeSession.id}/pause`, { method: "POST" });
        renderActiveState(data.session);
      } catch (err) {
        showError(err.message);
      }
    });

    resumeBtn.addEventListener("click", async () => {
      if (!activeSession) return;
      try {
        const data = await apiJson(`/api/v1/sessions/${activeSession.id}/resume`, { method: "POST" });
        renderActiveState(data.session);
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("tm-complete-btn").addEventListener("click", async () => {
      if (!activeSession) return;
      try {
        const ratingVal = document.getElementById("tm-rating").value;
        await apiJson(`/api/v1/sessions/${activeSession.id}/complete`, {
          method: "POST",
          body: JSON.stringify({
            focus_rating: ratingVal ? Number(ratingVal) : null,
            notes: document.getElementById("tm-notes").value.trim() || null,
            mark_block_completed: document.getElementById("tm-mark-block").checked,
            mark_task_done: document.getElementById("tm-mark-task").checked,
          }),
        });
        document.getElementById("tm-notes").value = "";
        renderActiveState(null);
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("tm-abandon-btn").addEventListener("click", async () => {
      if (!activeSession) return;
      try {
        await apiJson(`/api/v1/sessions/${activeSession.id}/abandon`, {
          method: "POST",
          body: JSON.stringify({ notes: document.getElementById("tm-notes").value.trim() || null }),
        });
        document.getElementById("tm-notes").value = "";
        renderActiveState(null);
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("manual-session-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        manSuccessEl.classList.add("hidden");
        await apiJson("/api/v1/sessions/manual", {
          method: "POST",
          body: JSON.stringify({
            track_slug: manTrackSelect.value,
            subject_id: manSubjectSelect.value || null,
            duration_minutes: Number(document.getElementById("man-duration").value || 60),
            focus_rating: Number(document.getElementById("man-rating").value || 4),
            notes: document.getElementById("man-notes").value.trim() || null,
          }),
        });
        document.getElementById("man-notes").value = "";
        manSuccessEl.textContent = "Manual session logged to Study History.";
        manSuccessEl.classList.remove("hidden");
      } catch (err) {
        showError(err.message);
      }
    });

    await Promise.all([loadContextOptions(), syncActive()]);
    tickInterval = setInterval(updateClockTick, 1000);
    setInterval(syncActive, 20000);
  });
})();
