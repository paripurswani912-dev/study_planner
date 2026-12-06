/* Study Planner — Phase 3 Daily Planner (Profiles, Editable Patterns, Blocks & Task Suggestions) */
(function () {
  const dateInput = document.getElementById("planner-date");
  if (!dateInput) return;

  const errEl = document.getElementById("planner-error");
  const profileSelect = document.getElementById("day-profile-select");
  const goalInput = document.getElementById("daily-goal-mins");
  const prioritiesInput = document.getElementById("top-priorities-input");
  const reflectionInput = document.getElementById("reflection-notes-input");
  const blocksListEl = document.getElementById("planner-blocks-list");
  const unscheduledEl = document.getElementById("unscheduled-tasks-drawer");
  const suggestionsEl = document.getElementById("task-suggestions-box");
  const anchorBannerEl = document.getElementById("gate-anchor-banner");
  const patternSelect = document.getElementById("pattern-select");

  const patternEditorCard = document.getElementById("pattern-editor-card");
  const patSlotsListEl = document.getElementById("pat-slots-list");
  const savedPatternsListEl = document.getElementById("saved-patterns-list");

  let cachedPatterns = [];
  let draftPatternSlots = [];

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

  async function apiJson(url, options = {}) {
    showError("");
    const resp = await window.StudyAuth.apiFetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  async function loadDay() {
    const planDate = dateInput.value;
    try {
      const [planData, unschedData, suggData, patData] = await Promise.all([
        apiJson(`/api/v1/daily-plans/${planDate}`),
        apiJson("/api/v1/tasks?pending_only=true&unscheduled=true"),
        apiJson(`/api/v1/daily-plans/${planDate}/suggestions`),
        apiJson("/api/v1/study-patterns"),
      ]);

      const dp = planData.daily_plan;
      profileSelect.value = dp.day_profile || "college";
      goalInput.value = dp.daily_goal_minutes || 240;
      prioritiesInput.value = (dp.top_priorities || []).join(", ");
      reflectionInput.value = dp.reflection_notes || "";

      const navProfilePill = document.querySelector(".profile-pill");
      if (navProfilePill) {
        navProfilePill.textContent = `Profile: ${PROFILE_LABELS[dp.day_profile] || dp.day_profile}`;
      }

      const rot = planData.gate_rotation || {};
      const anchorName = rot.anchor_subject ? rot.anchor_subject.name : "Mathematics (set in GATE Manager)";
      const curName = rot.current_subject ? rot.current_subject.name : "None configured";
      anchorBannerEl.innerHTML = `<strong>GATE Daily Anchor:</strong> ${esc(anchorName)} (${esc(rot.anchor_daily_minutes || 60)}m) &nbsp;|&nbsp; <strong>Rotating Subject:</strong> ${esc(curName)}`;

      cachedPatterns = patData.patterns || [];
      patternSelect.innerHTML =
        `<option value="">-- Select Study Pattern --</option>` +
        cachedPatterns.map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.day_profile)})</option>`).join("");

      renderBlocks(planData.blocks || []);
      renderUnscheduled(unschedData.tasks || []);
      renderSuggestions(suggData.suggestions || []);
      renderSavedPatterns();
    } catch (err) {
      showError(err.message);
    }
  }

  function renderDraftSlots() {
    if (draftPatternSlots.length === 0) {
      patSlotsListEl.innerHTML = `<div class="card-subtitle">No slots added yet. Use "+ Slot" below to build the template.</div>`;
      return;
    }
    patSlotsListEl.innerHTML = draftPatternSlots
      .map(
        (s, idx) => `
        <div class="rotation-row">
          <span><strong class="mono">${esc(s.start_time)}–${esc(s.end_time)}</strong> ${esc(s.title)} <span class="pill pill-neutral">${esc(s.block_kind)}</span> <span class="pill pill-petal">${esc(s.energy_level)}</span></span>
          <button type="button" class="btn btn-sm btn-danger-soft js-rm-slot" data-idx="${idx}">Remove</button>
        </div>
      `
      )
      .join("");
    patSlotsListEl.querySelectorAll(".js-rm-slot").forEach((btn) => {
      btn.addEventListener("click", () => {
        draftPatternSlots.splice(Number(btn.dataset.idx), 1);
        renderDraftSlots();
      });
    });
  }

  function renderSavedPatterns() {
    if (!savedPatternsListEl) return;
    if (cachedPatterns.length === 0) {
      savedPatternsListEl.innerHTML = `<div class="card-subtitle">No saved patterns yet.</div>`;
      return;
    }
    savedPatternsListEl.innerHTML = cachedPatterns
      .map(
        (p) => `
        <div class="rotation-row">
          <div>
            <strong>${esc(p.name)}</strong>
            <span class="pill pill-petal">${esc(p.day_profile)}</span>
            <span class="card-subtitle">${p.target_minutes}m goal • ${(p.template_slots || []).length} slots</span>
          </div>
          <div style="display:flex; gap:6px;">
            <button type="button" class="btn btn-secondary btn-sm js-edit-pat" data-id="${esc(p.id)}">Edit</button>
            <button type="button" class="btn btn-danger-soft btn-sm js-del-pat" data-id="${esc(p.id)}">Del</button>
          </div>
        </div>
      `
      )
      .join("");

    savedPatternsListEl.querySelectorAll(".js-edit-pat").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pat = cachedPatterns.find((item) => item.id === btn.dataset.id);
        if (!pat) return;
        document.getElementById("pat-id").value = pat.id;
        document.getElementById("pat-name").value = pat.name;
        document.getElementById("pat-profile").value = pat.day_profile;
        document.getElementById("pat-target").value = pat.target_minutes;
        draftPatternSlots = (pat.template_slots || []).map((s) => Object.assign({}, s));
        renderDraftSlots();
      });
    });

    savedPatternsListEl.querySelectorAll(".js-del-pat").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiJson(`/api/v1/study-patterns/${btn.dataset.id}`, { method: "DELETE" });
        await loadDay();
      });
    });
  }

  function renderBlocks(blocks) {
    if (blocks.length === 0) {
      blocksListEl.innerHTML = `<p style="color:var(--text-secondary);">No time blocks scheduled for this date yet.</p>`;
      return;
    }
    blocksListEl.innerHTML = blocks
      .map((b) => {
        const startHHMM = window.StudyTime.formatLocalTime(b.start_at);
        const endHHMM = window.StudyTime.formatLocalTime(b.end_at);
        const kindBadge = b.is_fixed ? "pill-neutral" : b.block_kind === "flexible_window" ? "pill-petal" : "pill-blue";
        return `
          <div class="schedule-row" data-block-id="${esc(b.id)}">
            <div>
              <strong class="mono">${esc(startHHMM)}–${esc(endHHMM)}</strong>
              <span> ${esc(b.title)}</span>
              <div>
                <span class="pill ${kindBadge}">${esc(b.block_kind)}</span>
                <span class="pill pill-petal">${esc(b.energy_level)}</span>
              </div>
            </div>
            <div style="display:flex; gap:6px; align-items:center;">
              <select class="mini-select js-blk-status">
                ${["planned", "completed", "skipped"]
                  .map((s) => `<option value="${s}" ${b.status === s ? "selected" : ""}>${s}</option>`)
                  .join("")}
              </select>
              <button type="button" class="btn btn-sm btn-danger-soft js-blk-del">Del</button>
            </div>
          </div>
        `;
      })
      .join("");

    blocksListEl.querySelectorAll(".js-blk-status").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const id = e.target.closest(".schedule-row").dataset.blockId;
        await apiJson(`/api/v1/schedule-blocks/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ status: e.target.value }),
        });
        await loadDay();
      });
    });

    blocksListEl.querySelectorAll(".js-blk-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const id = e.target.closest(".schedule-row").dataset.blockId;
        await apiJson(`/api/v1/schedule-blocks/${id}`, { method: "DELETE" });
        await loadDay();
      });
    });
  }

  function renderUnscheduled(tasks) {
    if (tasks.length === 0) {
      unscheduledEl.innerHTML = `<p style="color:var(--text-secondary);">All pending tasks are scheduled or backlog is clear.</p>`;
      return;
    }
    unscheduledEl.innerHTML = tasks
      .slice(0, 10)
      .map(
        (t) => `
        <div class="task-row">
          <div>
            <strong>${esc(t.title)}</strong>
            <div class="card-subtitle">${esc(t.energy_level)} energy • ${t.estimated_minutes ? `${t.estimated_minutes}m` : "30m est"}</div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm js-quick-sched" data-id="${esc(t.id)}" data-mins="${t.estimated_minutes || 45}">+ 18:00</button>
        </div>
      `
      )
      .join("");

    unscheduledEl.querySelectorAll(".js-quick-sched").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const mins = Number(btn.dataset.mins || 45);
        const start = new Date(window.StudyTime.localDateTimeToISO(dateInput.value, "18:00"));
        const end = new Date(start.getTime() + mins * 60000);
        await apiJson("/api/v1/schedule-blocks", {
          method: "POST",
          body: JSON.stringify({
            task_id: btn.dataset.id,
            start_at: start.toISOString(),
            end_at: end.toISOString(),
          }),
        });
        await loadDay();
      });
    });
  }

  function renderSuggestions(suggestions) {
    if (suggestions.length === 0) {
      suggestionsEl.innerHTML = `<p style="color:var(--text-secondary);">Add unscheduled tasks or flexible windows to see best-fit suggestions.</p>`;
      return;
    }
    suggestionsEl.innerHTML = suggestions
      .map(
        (s) => `
        <div style="margin-bottom:10px;">
          <div class="card-subtitle"><strong>${esc(s.window_source)}</strong> (${esc(window.StudyTime.formatLocalTime(s.start_at))}–${esc(window.StudyTime.formatLocalTime(s.end_at))}, ${s.available_minutes}m)</div>
          ${s.recommended_tasks
            .map(
              (m) => `
            <div class="task-row">
              <span>${esc(m.task.title)} <span class="pill pill-petal">${esc(m.task.energy_level)}</span></span>
              <button type="button" class="btn btn-primary btn-sm js-fit-task" data-id="${esc(m.task.id)}" data-start="${esc(s.start_at)}" data-mins="${m.task.estimated_minutes || 30}">Fit Here</button>
            </div>
          `
            )
            .join("")}
        </div>
      `
      )
      .join("");

    suggestionsEl.querySelectorAll(".js-fit-task").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const start = new Date(btn.dataset.start);
        const end = new Date(start.getTime() + Number(btn.dataset.mins || 30) * 60000);
        await apiJson("/api/v1/schedule-blocks", {
          method: "POST",
          body: JSON.stringify({
            task_id: btn.dataset.id,
            start_at: start.toISOString(),
            end_at: end.toISOString(),
          }),
        });
        await loadDay();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    dateInput.value = window.StudyTime.localDateISO();
    dateInput.addEventListener("change", () => loadDay());
    document.getElementById("planner-today-btn").addEventListener("click", () => {
      dateInput.value = window.StudyTime.localDateISO();
      loadDay();
    });

    document.getElementById("save-plan-btn").addEventListener("click", async () => {
      try {
        const priorities = prioritiesInput.value
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        await apiJson(`/api/v1/daily-plans/${dateInput.value}`, {
          method: "PUT",
          body: JSON.stringify({
            day_profile: profileSelect.value,
            daily_goal_minutes: Number(goalInput.value || 240),
            top_priorities: priorities,
            reflection_notes: reflectionInput.value,
          }),
        });
        await loadDay();
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("apply-pattern-btn").addEventListener("click", async () => {
      if (!patternSelect.value) return;
      try {
        await apiJson(`/api/v1/daily-plans/${dateInput.value}/apply-pattern`, {
          method: "POST",
          body: JSON.stringify({ pattern_id: patternSelect.value }),
        });
        await loadDay();
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("toggle-pattern-editor-btn").addEventListener("click", () => {
      patternEditorCard.classList.toggle("hidden");
      renderDraftSlots();
    });
    document.getElementById("close-pattern-editor-btn").addEventListener("click", () => {
      patternEditorCard.classList.add("hidden");
    });

    document.getElementById("add-slot-btn").addEventListener("click", () => {
      const start = document.getElementById("slot-start").value;
      const end = document.getElementById("slot-end").value;
      const title = document.getElementById("slot-title").value.trim();
      const kind = document.getElementById("slot-kind").value;
      const energy = document.getElementById("slot-energy").value;
      if (!start || !end || !title) {
        showError("Slot start, end, and title are required.");
        return;
      }
      draftPatternSlots.push({
        start_time: start,
        end_time: end,
        title,
        block_kind: kind,
        energy_level: energy,
        is_fixed: kind === "fixed_commitment",
      });
      document.getElementById("slot-title").value = "";
      renderDraftSlots();
    });

    document.getElementById("pattern-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const patId = document.getElementById("pat-id").value;
        const payload = {
          name: document.getElementById("pat-name").value.trim(),
          day_profile: document.getElementById("pat-profile").value,
          target_minutes: Number(document.getElementById("pat-target").value || 240),
          template_slots: draftPatternSlots,
        };
        if (patId) {
          await apiJson(`/api/v1/study-patterns/${patId}`, {
            method: "PATCH",
            body: JSON.stringify(payload),
          });
        } else {
          await apiJson("/api/v1/study-patterns", {
            method: "POST",
            body: JSON.stringify(payload),
          });
        }
        document.getElementById("pat-id").value = "";
        e.target.reset();
        draftPatternSlots = [];
        renderDraftSlots();
        await loadDay();
      } catch (err) {
        showError(err.message);
      }
    });

    document.getElementById("add-block-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const d = dateInput.value;
        await apiJson("/api/v1/schedule-blocks", {
          method: "POST",
          body: JSON.stringify({
            title: document.getElementById("blk-title").value.trim(),
            block_kind: document.getElementById("blk-kind").value,
            energy_level: document.getElementById("blk-energy").value,
            start_at: window.StudyTime.localDateTimeToISO(d, document.getElementById("blk-start").value),
            end_at: window.StudyTime.localDateTimeToISO(d, document.getElementById("blk-end").value),
          }),
        });
        e.target.reset();
        await loadDay();
      } catch (err) {
        showError(err.message);
      }
    });

    await loadDay();
  });
})();
