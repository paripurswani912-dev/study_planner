/* Study Planner — Phase 2 Interactive OneNote 3-Panel Workspace Controller */
(function () {
  const shell = document.getElementById("workspace-shell");
  if (!shell || shell.dataset.dynamic !== "true") return;

  const trackSlug = shell.dataset.trackSlug;
  const itemNoun = shell.dataset.itemNoun || "Subject";
  const overviewLabel = shell.dataset.overviewLabel || "Overview";
  const assessmentTypes = JSON.parse(shell.dataset.assessmentTypes || "[]");

  const midListEl = document.getElementById("mid-list");
  const centralEl = document.getElementById("central-content");
  const errorEl = document.getElementById("workspace-error");
  const addSubjectForm = document.getElementById("add-subject-form");
  const toggleAddBtn = document.getElementById("toggle-add-subject-btn");
  const cancelAddBtn = document.getElementById("cancel-add-subject-btn");
  const semesterFilterEl = document.getElementById("semester-filter");
  const backBtn = document.getElementById("mobile-back-btn");

  const state = {
    subjects: [],
    assessments: [],
    rotation: null,
    selectedMode: "overview", // "overview" | subjectId
    activeTab: "topics", // "topics" | "assessments"
    topicFilter: "all",
    topics: [],
  };

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showError(msg) {
    if (!errorEl) return;
    if (!msg) {
      errorEl.textContent = "";
      errorEl.classList.remove("visible");
      return;
    }
    errorEl.textContent = msg;
    errorEl.classList.add("visible");
  }

  async function apiJson(url, options = {}) {
    showError("");
    const resp = await window.StudyAuth.apiFetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function renderSemesterOptions() {
    if (!semesterFilterEl) return;
    const current = semesterFilterEl.value;
    const semesters = Array.from(
      new Set(state.subjects.map((s) => s.semester).filter(Boolean))
    ).sort();
    semesterFilterEl.innerHTML =
      `<option value="">All Semesters</option>` +
      semesters.map((sem) => `<option value="${esc(sem)}">${esc(sem)}</option>`).join("");
    semesterFilterEl.value = current;
  }

  function renderMiddlePanel() {
    const selectedSem = semesterFilterEl ? semesterFilterEl.value : "";
    const filtered = selectedSem
      ? state.subjects.filter((s) => s.semester === selectedSem)
      : state.subjects;

    const overviewActive = state.selectedMode === "overview" ? "active" : "";
    let html = `
      <button type="button" class="mid-item ${overviewActive}" data-mode="overview">
        <span>${esc(overviewLabel)}</span>
        <span class="mid-item-meta">${state.assessments.length} items</span>
      </button>
    `;

    filtered.forEach((subj) => {
      const active = state.selectedMode === subj.id ? "active" : "";
      const p = subj.progress || {};
      const metaText =
        trackSlug === "gate"
          ? `C ${p.concept_progress_pct ?? 0}% • P ${p.pyq_progress_pct ?? 0}%`
          : subj.credits
          ? `${subj.credits} Cr`
          : `${p.concept_progress_pct ?? 0}%`;

      html += `
        <button type="button" class="mid-item ${active}" data-mode="${esc(subj.id)}">
          <span>${esc(subj.name)}</span>
          <span class="mid-item-meta mono">${esc(metaText)}</span>
        </button>
      `;
    });

    midListEl.innerHTML = html;
    midListEl.querySelectorAll(".mid-item").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selectedMode = btn.dataset.mode;
        state.activeTab = "topics";
        state.topicFilter = "all";
        renderMiddlePanel();
        shell.classList.add("mobile-detail-open");
        await renderCentralPanel();
      });
    });
  }

  function renderAssessmentsSection(assessments, subjectId) {
    const typeOptions = assessmentTypes
      .map((t) => `<option value="${esc(t.value)}">${esc(t.label)}</option>`)
      .join("");

    const rowsHtml =
      assessments.length === 0
        ? `<p style="color:var(--text-secondary);">No items recorded yet.</p>`
        : `
          <div class="topic-table-wrap">
            <table class="topic-table">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Score</th>
                  <th>Accuracy %</th>
                  <th>Due / Date</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                ${assessments
                  .map(
                    (a) => `
                  <tr data-assessment-id="${esc(a.id)}">
                    <td>
                      <strong>${esc(a.title)}</strong>
                      ${a.subject_name ? `<div class="card-subtitle">${esc(a.subject_name)}</div>` : ""}
                    </td>
                    <td><span class="pill pill-neutral">${esc(a.assessment_type)}</span></td>
                    <td>
                      <select class="mini-select js-assess-status">
                        ${["upcoming", "in_progress", "completed", "missed"]
                          .map(
                            (st) =>
                              `<option value="${st}" ${a.status === st ? "selected" : ""}>${st}</option>`
                          )
                          .join("")}
                      </select>
                    </td>
                    <td class="mono">${a.score !== null ? esc(a.score) : "—"}${a.max_score !== null ? ` / ${esc(a.max_score)}` : ""}</td>
                    <td class="mono">${a.accuracy_pct !== null ? `${esc(a.accuracy_pct)}%` : "—"}</td>
                    <td class="mono">${a.due_at ? esc(window.StudyTime.formatLocalDate(a.due_at)) : a.scheduled_at ? esc(window.StudyTime.formatLocalDate(a.scheduled_at)) : "—"}</td>
                    <td>
                      <button type="button" class="btn btn-sm btn-danger-soft js-assess-del">Delete</button>
                    </td>
                  </tr>
                `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        `;

    return `
      <form id="add-assessment-form" class="inline-form-row">
        <div class="form-field" style="flex:2;">
          <label class="form-label" for="assess-title">Title</label>
          <input class="form-input" id="assess-title" required placeholder="e.g., Full Mock #4 / Assignment 2">
        </div>
        <div class="form-field">
          <label class="form-label" for="assess-type">Type</label>
          <select class="form-input" id="assess-type">${typeOptions}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="assess-due">Due / Date</label>
          <input class="form-input" id="assess-due" type="date">
        </div>
        <div class="form-field" style="max-width:95px;">
          <label class="form-label" for="assess-score">Score</label>
          <input class="form-input" id="assess-score" type="number" step="0.5">
        </div>
        <div class="form-field" style="max-width:95px;">
          <label class="form-label" for="assess-max">Max</label>
          <input class="form-input" id="assess-max" type="number" step="0.5">
        </div>
        <div class="form-field" style="max-width:95px;">
          <label class="form-label" for="assess-acc">Acc %</label>
          <input class="form-input" id="assess-acc" type="number" step="0.1" min="0" max="100">
        </div>
        <button type="submit" class="btn btn-primary">+ Add</button>
      </form>
      ${rowsHtml}
    `;
  }

  function wireAssessmentEvents(subjectId) {
    const form = document.getElementById("add-assessment-form");
    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const dueDate = document.getElementById("assess-due").value;
          await apiJson("/api/v1/assessments", {
            method: "POST",
            body: JSON.stringify({
              track_slug: trackSlug,
              subject_id: subjectId || null,
              title: document.getElementById("assess-title").value.trim(),
              assessment_type: document.getElementById("assess-type").value,
              due_at: dueDate ? window.StudyTime.localDateTimeToISO(dueDate, "23:59") : null,
              score: document.getElementById("assess-score").value || null,
              max_score: document.getElementById("assess-max").value || null,
              accuracy_pct: document.getElementById("assess-acc").value || null,
            }),
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    }

    centralEl.querySelectorAll(".js-assess-status").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const row = e.target.closest("tr");
        try {
          await apiJson(`/api/v1/assessments/${row.dataset.assessmentId}`, {
            method: "PATCH",
            body: JSON.stringify({ status: e.target.value }),
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    });

    centralEl.querySelectorAll(".js-assess-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const row = e.target.closest("tr");
        try {
          await apiJson(`/api/v1/assessments/${row.dataset.assessmentId}`, {
            method: "DELETE",
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    });
  }

  function renderGateRotationCard() {
    if (trackSlug !== "gate" || !state.rotation) return "";
    const rot = state.rotation;
    const anchorOpts =
      `<option value="">-- Select Mathematics Subject --</option>` +
      rot.available_subjects
        .map(
          (s) =>
            `<option value="${esc(s.id)}" ${rot.anchor_subject_id === s.id ? "selected" : ""}>${esc(s.name)}</option>`
        )
        .join("");

    const notInRotation = rot.available_subjects.filter(
      (s) => !rot.rotation_order.includes(s.id) && s.id !== rot.anchor_subject_id
    );

    const queueHtml =
      rot.rotation_subjects.length === 0
        ? `<p style="color:var(--text-secondary); margin: 8px 0;">Add GATE subjects to build your rotating study queue.</p>`
        : `<div class="rotation-list">
            ${rot.rotation_subjects
              .map((s, idx) => {
                const isCur = rot.current_subject && rot.current_subject.id === s.id;
                return `
                  <div class="rotation-row ${isCur ? "is-current" : ""}" data-idx="${idx}">
                    <div>
                      <strong>${idx + 1}. ${esc(s.name)}</strong>
                      ${isCur ? `<span class="pill pill-blue" style="margin-left:8px;">Current Focus</span>` : ""}
                    </div>
                    <div style="display:flex; gap:4px;">
                      <button type="button" class="btn btn-secondary btn-sm js-rot-up" ${idx === 0 ? "disabled" : ""}>↑</button>
                      <button type="button" class="btn btn-secondary btn-sm js-rot-down" ${idx === rot.rotation_subjects.length - 1 ? "disabled" : ""}>↓</button>
                      <button type="button" class="btn btn-sm btn-danger-soft js-rot-remove">Remove</button>
                    </div>
                  </div>
                `;
              })
              .join("")}
          </div>`;

    return `
      <div class="rotation-card">
        <div class="card-header">
          <div>
            <h3 class="card-title">GATE Subject Rotation &amp; Mathematics Daily Anchor</h3>
            <div class="card-subtitle">
              Daily Anchor: <strong>${rot.anchor_subject ? esc(rot.anchor_subject.name) : "Unassigned"}</strong> (${esc(rot.anchor_daily_minutes)}m/day)
              • Today's Rotating: <strong>${rot.current_subject ? esc(rot.current_subject.name) : "None"}</strong>
              ${rot.next_subject ? ` • Next: ${esc(rot.next_subject.name)}` : ""}
            </div>
          </div>
          <button id="advance-rotation-btn" type="button" class="btn btn-primary btn-sm">Advance Rotation →</button>
        </div>

        <div class="inline-form-row" style="background: var(--bg-surface); margin-bottom: 10px;">
          <div class="form-field" style="flex:2;">
            <label class="form-label" for="rot-anchor-select">Daily Anchor Subject (Mathematics)</label>
            <select id="rot-anchor-select" class="form-input">${anchorOpts}</select>
          </div>
          <div class="form-field" style="max-width:140px;">
            <label class="form-label" for="rot-anchor-mins">Anchor Mins/Day</label>
            <input id="rot-anchor-mins" class="form-input" type="number" min="10" max="360" value="${esc(rot.anchor_daily_minutes)}">
          </div>
          <button id="save-anchor-btn" type="button" class="btn btn-secondary">Save Anchor</button>
        </div>

        ${queueHtml}

        ${
          notInRotation.length > 0
            ? `<div style="display:flex; gap:8px; align-items:center; margin-top:8px;">
                <select id="rot-add-select" class="mini-select" style="flex:1; height:34px;">
                  ${notInRotation.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")}
                </select>
                <button id="rot-add-btn" type="button" class="btn btn-secondary btn-sm">+ Add to Rotation</button>
              </div>`
            : ""
        }
      </div>
    `;
  }

  function wireGateRotationEvents() {
    if (trackSlug !== "gate" || !state.rotation) return;
    const rot = state.rotation;

    const saveAnchorBtn = document.getElementById("save-anchor-btn");
    if (saveAnchorBtn) {
      saveAnchorBtn.addEventListener("click", async () => {
        try {
          state.rotation = await apiJson("/api/v1/gate/rotation", {
            method: "PUT",
            body: JSON.stringify({
              anchor_subject_id: document.getElementById("rot-anchor-select").value || null,
              anchor_daily_minutes: Number(document.getElementById("rot-anchor-mins").value || 60),
            }),
          });
          await renderCentralPanel();
        } catch (err) {
          showError(err.message);
        }
      });
    }

    const advBtn = document.getElementById("advance-rotation-btn");
    if (advBtn) {
      advBtn.addEventListener("click", async () => {
        try {
          state.rotation = await apiJson("/api/v1/gate/rotation/advance", {
            method: "POST",
          });
          await renderCentralPanel();
        } catch (err) {
          showError(err.message);
        }
      });
    }

    const addRotBtn = document.getElementById("rot-add-btn");
    if (addRotBtn) {
      addRotBtn.addEventListener("click", async () => {
        const sel = document.getElementById("rot-add-select");
        if (!sel || !sel.value) return;
        const newOrder = [...rot.rotation_order, sel.value];
        try {
          state.rotation = await apiJson("/api/v1/gate/rotation", {
            method: "PUT",
            body: JSON.stringify({ rotation_order: newOrder }),
          });
          await renderCentralPanel();
        } catch (err) {
          showError(err.message);
        }
      });
    }

    const reorder = async (nextOrder) => {
      try {
        state.rotation = await apiJson("/api/v1/gate/rotation", {
          method: "PUT",
          body: JSON.stringify({ rotation_order: nextOrder }),
        });
        await renderCentralPanel();
      } catch (err) {
        showError(err.message);
      }
    };

    centralEl.querySelectorAll(".js-rot-up").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.closest(".rotation-row").dataset.idx);
        if (idx <= 0) return;
        const order = [...rot.rotation_order];
        [order[idx - 1], order[idx]] = [order[idx], order[idx - 1]];
        reorder(order);
      });
    });

    centralEl.querySelectorAll(".js-rot-down").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.closest(".rotation-row").dataset.idx);
        if (idx >= rot.rotation_order.length - 1) return;
        const order = [...rot.rotation_order];
        [order[idx + 1], order[idx]] = [order[idx], order[idx + 1]];
        reorder(order);
      });
    });

    centralEl.querySelectorAll(".js-rot-remove").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.closest(".rotation-row").dataset.idx);
        const order = rot.rotation_order.filter((_, i) => i !== idx);
        reorder(order);
      });
    });
  }

  function renderOverview() {
    centralEl.innerHTML = `
      <div class="card-header">
        <div>
          <h2 class="card-title" style="font-size:18px; color:var(--color-indigo);">${esc(overviewLabel)}</h2>
          <div class="card-subtitle">${state.subjects.length} ${esc(itemNoun.toLowerCase())}(s) tracked • ${state.assessments.length} assessment(s)</div>
        </div>
      </div>
      ${renderGateRotationCard()}
      <h3 class="card-title" style="margin-bottom:10px;">Track Assessments, Projects &amp; Deadlines</h3>
      ${renderAssessmentsSection(state.assessments, null)}
    `;
    wireGateRotationEvents();
    wireAssessmentEvents(null);
  }

  async function renderSubjectDetail(subjectId) {
    const subj = state.subjects.find((s) => s.id === subjectId);
    if (!subj) {
      state.selectedMode = "overview";
      renderOverview();
      return;
    }

    const params = new URLSearchParams();
    if (state.topicFilter === "weak") params.set("weak_only", "true");
    if (state.topicFilter === "revision") params.set("revision_due", "true");
    if (state.topicFilter === "concept_pending") params.set("concept_status", "not_started");
    if (state.topicFilter === "pyq_pending") params.set("pyq_status", "not_started");

    const topicData = await apiJson(
      `/api/v1/subjects/${subj.id}/topics${params.toString() ? "?" + params.toString() : ""}`
    );
    state.topics = topicData.topics || [];
    const subjAssessments = state.assessments.filter((a) => a.subject_id === subj.id);
    const p = subj.progress || {};

    const metaParts = [];
    if (subj.code) metaParts.push(subj.code);
    if (subj.semester) metaParts.push(subj.semester);
    if (subj.credits !== null) metaParts.push(`${subj.credits} Credits`);
    if (subj.weightage_marks !== null) metaParts.push(`Weightage: ${subj.weightage_marks} Marks`);
    if (subj.category) metaParts.push(subj.category);

    const tabsHtml = `
      <div class="tab-strip">
        <button type="button" class="tab-btn ${state.activeTab === "topics" ? "active" : ""}" data-tab="topics">
          Topics (${p.topics_count ?? state.topics.length})
        </button>
        <button type="button" class="tab-btn ${state.activeTab === "assessments" ? "active" : ""}" data-tab="assessments">
          Assessments (${subjAssessments.length})
        </button>
        <button type="button" class="tab-btn ${state.activeTab === "resources" ? "active" : ""}" data-tab="resources">
          Resources
        </button>
      </div>
    `;

    let bodyHtml = "";
    if (state.activeTab === "assessments") {
      bodyHtml = renderAssessmentsSection(subjAssessments, subj.id);
    } else if (state.activeTab === "resources") {
      const resData = await apiJson(`/api/v1/resources?subject_id=${subj.id}`);
      const items = resData.resources || [];
      bodyHtml = `
        <div class="workspace-toolbar" style="margin-bottom:10px;">
          <span class="card-subtitle">Subject links, notes &amp; files (${items.length})</span>
          <a href="/resources" class="btn btn-secondary btn-sm">Open Resource Library →</a>
        </div>
        ${
          items.length === 0
            ? `<p style="color:var(--text-secondary);">No resources attached to this ${esc(itemNoun.toLowerCase())} yet. Add them in <a href="/resources" style="text-decoration:underline;">Resource Library</a>.</p>`
            : items
                .map(
                  (r) => `
                  <div class="rotation-row" style="margin-bottom:8px;">
                    <div>
                      <strong>${esc(r.title)}</strong>
                      <span class="pill pill-blue" style="margin-left:6px;">${esc(r.resource_type)}</span>
                      ${r.external_url ? `<div class="card-subtitle"><a href="${esc(r.external_url)}" target="_blank" rel="noopener noreferrer">${esc(r.external_url)}</a></div>` : ""}
                      ${r.markdown_content ? `<div class="card-subtitle">${esc(r.markdown_content)}</div>` : ""}
                    </div>
                    ${r.original_filename ? `<span class="pill pill-petal">${esc(r.original_filename)}</span>` : ""}
                  </div>
                `
                )
                .join("")
        }
      `;
    } else {
      const filters = [
        ["all", "All"],
        ["weak", "Weak Only"],
        ["revision", "Revision Due"],
        ["concept_pending", "Concept Pending"],
        ["pyq_pending", "PYQ Pending"],
      ];

      bodyHtml = `
        <div class="filter-strip">
          ${filters
            .map(
              ([key, label]) =>
                `<button type="button" class="chip-btn ${state.topicFilter === key ? "active" : ""}" data-filter="${key}">${label}</button>`
            )
            .join("")}
        </div>

        <form id="add-topic-form" class="inline-form-row">
          <div class="form-field" style="flex:2;">
            <label class="form-label" for="topic-title">New Topic</label>
            <input class="form-input" id="topic-title" required placeholder="e.g., Virtual Memory & Page Replacement">
          </div>
          <div class="form-field" style="max-width:120px;">
            <label class="form-label" for="topic-pyq-target">PYQ Target</label>
            <input class="form-input" id="topic-pyq-target" type="number" min="0" placeholder="25">
          </div>
          <div class="form-field" style="max-width:120px;">
            <label class="form-label" for="topic-est-mins">Est. Mins</label>
            <input class="form-input" id="topic-est-mins" type="number" min="1" placeholder="90">
          </div>
          <button type="submit" class="btn btn-primary">+ Add Topic</button>
        </form>

        ${
          state.topics.length === 0
            ? `<p style="color:var(--text-secondary);">No topics match this filter yet.</p>`
            : `
              <div class="topic-table-wrap">
                <table class="topic-table">
                  <thead>
                    <tr>
                      <th>Topic</th>
                      <th>Concept</th>
                      <th>PYQs</th>
                      <th>Revision &amp; Next Date</th>
                      <th>Conf.</th>
                      <th>Weak</th>
                      <th>Practice %</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    ${state.topics
                      .map(
                        (t) => `
                      <tr data-topic-id="${esc(t.id)}">
                        <td>
                          <strong>${esc(t.title)}</strong>
                          ${t.notes ? `<div class="card-subtitle">${esc(t.notes)}</div>` : ""}
                        </td>
                        <td>
                          <select class="mini-select js-topic-field" data-field="concept_status">
                            ${[
                              ["not_started", "Not Started"],
                              ["in_progress", "In Progress"],
                              ["completed", "Completed"],
                            ]
                              .map(
                                ([v, lbl]) =>
                                  `<option value="${v}" ${t.concept_status === v ? "selected" : ""}>${lbl}</option>`
                              )
                              .join("")}
                          </select>
                        </td>
                        <td>
                          <div style="display:flex; gap:4px; align-items:center;">
                            <select class="mini-select js-topic-field" data-field="pyq_status">
                              ${[
                                ["not_started", "Not Started"],
                                ["in_progress", "In Progress"],
                                ["completed", "Completed"],
                                ["not_applicable", "N/A"],
                              ]
                                .map(
                                  ([v, lbl]) =>
                                    `<option value="${v}" ${t.pyq_status === v ? "selected" : ""}>${lbl}</option>`
                                )
                                .join("")}
                            </select>
                            <input class="mini-input mini-input-num mono js-topic-field" data-field="pyq_solved_count" type="number" min="0" value="${esc(t.pyq_solved_count)}" title="PYQs solved">
                          </div>
                        </td>
                        <td>
                          <div style="display:flex; gap:4px; align-items:center;">
                            <select class="mini-select js-topic-field" data-field="revision_status">
                              ${[
                                ["none", "None"],
                                ["due", "Due"],
                                ["scheduled", "Scheduled"],
                                ["revised", "Revised"],
                              ]
                                .map(
                                  ([v, lbl]) =>
                                    `<option value="${v}" ${t.revision_status === v ? "selected" : ""}>${lbl}</option>`
                                )
                                .join("")}
                            </select>
                            <input class="mini-input mono js-topic-field" data-field="next_revision_date" type="date" value="${esc(t.next_revision_date || "")}">
                          </div>
                        </td>
                        <td>
                          <select class="mini-select mono js-topic-field" data-field="confidence_level">
                            ${[0, 1, 2, 3, 4, 5]
                              .map(
                                (n) =>
                                  `<option value="${n}" ${t.confidence_level === n ? "selected" : ""}>${n}/5</option>`
                              )
                              .join("")}
                          </select>
                        </td>
                        <td>
                          <button type="button" class="weak-toggle ${t.is_weak ? "is-weak" : ""} js-topic-weak">
                            ${t.is_weak ? "Weak" : "Normal"}
                          </button>
                        </td>
                        <td>
                          <input class="mini-input mini-input-num mono js-topic-field" data-field="practice_accuracy_pct" type="number" min="0" max="100" step="0.5" placeholder="—" value="${t.practice_accuracy_pct !== null ? esc(t.practice_accuracy_pct) : ""}">
                        </td>
                        <td>
                          <button type="button" class="btn btn-sm btn-danger-soft js-topic-del">Del</button>
                        </td>
                      </tr>
                    `
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>
            `
        }
      `;
    }

    centralEl.innerHTML = `
      <div class="workspace-toolbar">
        <div>
          <h2 class="card-title" style="font-size:19px; color:var(--color-indigo);">${esc(subj.name)}</h2>
          <div class="card-subtitle">${esc(metaParts.join(" • ") || "Active Subject")}</div>
        </div>
        <button id="delete-subject-btn" type="button" class="btn btn-sm btn-danger-soft">Delete ${esc(itemNoun)}</button>
      </div>

      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px;">
        <div>
          <div class="card-subtitle" style="margin-bottom:4px;">
            Concept Completion: <strong class="mono">${p.concept_progress_pct ?? 0}%</strong> (${p.concept_completed_count ?? 0}/${p.topics_count ?? 0})
          </div>
          <div class="progress-track"><div class="progress-fill-blue" style="width:${p.concept_progress_pct ?? 0}%"></div></div>
        </div>
        <div>
          <div class="card-subtitle" style="margin-bottom:4px;">
            PYQ Completion: <strong class="mono">${p.pyq_progress_pct ?? 0}%</strong> (${p.pyq_completed_count ?? 0}/${p.pyq_applicable_count ?? 0})
          </div>
          <div class="progress-track"><div class="progress-fill-blush" style="width:${p.pyq_progress_pct ?? 0}%"></div></div>
        </div>
      </div>

      ${tabsHtml}
      ${bodyHtml}
    `;

    document.getElementById("delete-subject-btn").addEventListener("click", async () => {
      try {
        await apiJson(`/api/v1/subjects/${subj.id}`, { method: "DELETE" });
        state.selectedMode = "overview";
        shell.classList.remove("mobile-detail-open");
        await loadWorkspaceData();
      } catch (err) {
        showError(err.message);
      }
    });

    centralEl.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.activeTab = btn.dataset.tab;
        await renderCentralPanel();
      });
    });

    if (state.activeTab === "assessments") {
      wireAssessmentEvents(subj.id);
      return;
    }

    centralEl.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.topicFilter = btn.dataset.filter;
        await renderCentralPanel();
      });
    });

    const addTopicForm = document.getElementById("add-topic-form");
    if (addTopicForm) {
      addTopicForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          await apiJson(`/api/v1/subjects/${subj.id}/topics`, {
            method: "POST",
            body: JSON.stringify({
              title: document.getElementById("topic-title").value.trim(),
              pyq_target_count: document.getElementById("topic-pyq-target").value || null,
              estimated_minutes: document.getElementById("topic-est-mins").value || null,
            }),
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    }

    centralEl.querySelectorAll(".js-topic-field").forEach((input) => {
      input.addEventListener("change", async (e) => {
        const row = e.target.closest("tr");
        const field = e.target.dataset.field;
        const val = e.target.value === "" ? null : e.target.value;
        try {
          await apiJson(`/api/v1/topics/${row.dataset.topicId}`, {
            method: "PATCH",
            body: JSON.stringify({ [field]: val }),
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    });

    centralEl.querySelectorAll(".js-topic-weak").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const row = e.target.closest("tr");
        const nextWeak = !btn.classList.contains("is-weak");
        try {
          await apiJson(`/api/v1/topics/${row.dataset.topicId}`, {
            method: "PATCH",
            body: JSON.stringify({ is_weak: nextWeak }),
          });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    });

    centralEl.querySelectorAll(".js-topic-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const row = e.target.closest("tr");
        try {
          await apiJson(`/api/v1/topics/${row.dataset.topicId}`, { method: "DELETE" });
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    });
  }

  async function renderCentralPanel() {
    if (state.selectedMode === "overview") {
      renderOverview();
    } else {
      await renderSubjectDetail(state.selectedMode);
    }
  }

  async function loadWorkspaceData() {
    try {
      const [subjData, assessData, rotData] = await Promise.all([
        apiJson(`/api/v1/subjects?track_slug=${encodeURIComponent(trackSlug)}`),
        apiJson(`/api/v1/assessments?track_slug=${encodeURIComponent(trackSlug)}`),
        trackSlug === "gate" ? apiJson("/api/v1/gate/rotation") : Promise.resolve(null),
      ]);
      state.subjects = subjData.subjects || [];
      state.assessments = assessData.assessments || [];
      state.rotation = rotData;
      renderSemesterOptions();
      renderMiddlePanel();
      await renderCentralPanel();
    } catch (err) {
      showError(err.message);
    }
  }

  function wireShellEvents() {
    if (toggleAddBtn && addSubjectForm) {
      toggleAddBtn.addEventListener("click", () => {
        addSubjectForm.classList.toggle("hidden");
      });
    }
    if (cancelAddBtn && addSubjectForm) {
      cancelAddBtn.addEventListener("click", () => {
        addSubjectForm.classList.add("hidden");
      });
    }
    if (addSubjectForm) {
      addSubjectForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const payload = {
            track_slug: trackSlug,
            name: document.getElementById("subj-name").value.trim(),
            code: document.getElementById("subj-code").value.trim() || null,
          };
          const semEl = document.getElementById("subj-semester");
          const credEl = document.getElementById("subj-credits");
          const wtEl = document.getElementById("subj-weightage");
          const catEl = document.getElementById("subj-category");
          if (semEl) payload.semester = semEl.value.trim() || null;
          if (credEl && credEl.value) payload.credits = credEl.value;
          if (wtEl && wtEl.value) payload.weightage_marks = wtEl.value;
          if (catEl && catEl.value) payload.category = catEl.value.trim();

          const res = await apiJson("/api/v1/subjects", {
            method: "POST",
            body: JSON.stringify(payload),
          });
          addSubjectForm.reset();
          addSubjectForm.classList.add("hidden");
          state.selectedMode = res.subject.id;
          shell.classList.add("mobile-detail-open");
          await loadWorkspaceData();
        } catch (err) {
          showError(err.message);
        }
      });
    }
    if (semesterFilterEl) {
      semesterFilterEl.addEventListener("change", () => renderMiddlePanel());
    }
    if (backBtn) {
      backBtn.addEventListener("click", () => {
        shell.classList.remove("mobile-detail-open");
      });
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    wireShellEvents();
    const user = await window.StudyAuth.ensureAuthenticated();
    if (user) {
      await loadWorkspaceData();
    }
  });
})();
