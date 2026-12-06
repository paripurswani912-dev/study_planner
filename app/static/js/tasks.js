/* Study Planner — Phase 3 Task Backlog & Filtered PDF/TXT Export */
(function () {
  const container = document.getElementById("tasks-table-container");
  if (!container) return;

  const errEl = document.getElementById("tasks-error");
  const filterStatus = document.getElementById("filter-status");
  const filterTrack = document.getElementById("filter-track");
  const filterEnergy = document.getElementById("filter-energy");
  const filterPriority = document.getElementById("filter-priority");
  const filterCategory = document.getElementById("filter-category");
  const schedModal = document.getElementById("schedule-modal");

  const PRIO_LABEL = { 1: "Low", 2: "Medium", 3: "High", 4: "Urgent" };
  let selectedIds = new Set();

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showError(msg) {
    if (!errEl) return;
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

  function buildFilterQuery(forExport = false) {
    const params = new URLSearchParams();
    const st = filterStatus.value;
    if (st === "pending") params.set("pending_only", "true");
    else if (st === "overdue") params.set("overdue", "true");
    else if (st === "unscheduled") params.set("unscheduled", "true");
    else if (st === "done") params.set("status", "done");

    if (filterTrack.value) params.set("track_slug", filterTrack.value);
    if (filterEnergy.value) params.set("energy_level", filterEnergy.value);
    if (filterPriority.value) params.set("priority", filterPriority.value);
    if (filterCategory.value.trim()) params.set("category", filterCategory.value.trim());
    if (forExport && selectedIds.size > 0) {
      params.set("ids", Array.from(selectedIds).join(","));
    }
    return params;
  }

  async function loadTasks() {
    try {
      if (!navigator.onLine && window.StudySync) {
        const cached = await window.StudySync.getCachedByType("task");
        const st = filterStatus.value;
        const filtered = cached.filter((t) => {
          if (st === "pending" && !["todo", "in_progress"].includes(t.status)) return false;
          if (st === "done" && t.status !== "done") return false;
          if (filterTrack.value && t.track_slug !== filterTrack.value) return false;
          if (filterEnergy.value && t.energy_level !== filterEnergy.value) return false;
          if (filterPriority.value && String(t.priority) !== filterPriority.value) return false;
          return true;
        });
        renderTasks(filtered);
        return;
      }
      const params = buildFilterQuery(false);
      const data = await apiJson(`/api/v1/tasks?${params.toString()}`);
      renderTasks(data.tasks || []);
    } catch (err) {
      if (window.StudySync) {
        const cached = await window.StudySync.getCachedByType("task");
        if (cached.length > 0) {
          renderTasks(cached);
          return;
        }
      }
      showError(err.message);
    }
  }

  function renderTasks(tasks) {
    if (tasks.length === 0) {
      container.innerHTML = `<p style="color:var(--text-secondary);">No tasks match these filters.</p>`;
      return;
    }

    container.innerHTML = `
      <div class="topic-table-wrap">
        <table class="topic-table">
          <thead>
            <tr>
              <th><input id="select-all-tasks" type="checkbox" title="Select all for export"></th>
              <th>Task</th>
              <th>Track / Cat</th>
              <th>Priority</th>
              <th>Energy</th>
              <th>Est.</th>
              <th>Due</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${tasks
              .map(
                (t) => `
              <tr data-task-id="${esc(t.id)}" data-task-title="${esc(t.title)}" data-task-version="${esc(t.version || 1)}">
                <td><input type="checkbox" class="js-task-select" ${selectedIds.has(t.id) ? "checked" : ""}></td>
                <td>
                  <strong>${esc(t.title)}</strong>
                  <div class="card-subtitle">${t.is_scheduled ? `${t.scheduled_blocks_count} block(s) scheduled` : "Unscheduled"}</div>
                </td>
                <td>
                  <span class="pill pill-neutral">${esc(t.track_slug || "general")}</span>
                  ${t.category ? `<span class="card-subtitle"> ${esc(t.category)}</span>` : ""}
                </td>
                <td><span class="pill ${t.priority >= 3 ? "pill-blush" : "pill-blue"}">${PRIO_LABEL[t.priority] || "Med"}</span></td>
                <td><span class="pill pill-petal">${esc(t.energy_level)}</span></td>
                <td class="mono">${t.estimated_minutes ? `${esc(t.estimated_minutes)}m` : "—"}</td>
                <td class="mono">${t.due_at ? esc(window.StudyTime.formatLocalDate(t.due_at)) : "—"}</td>
                <td>
                  <select class="mini-select js-task-status">
                    ${["todo", "in_progress", "done", "cancelled"]
                      .map((s) => `<option value="${s}" ${t.status === s ? "selected" : ""}>${s}</option>`)
                      .join("")}
                  </select>
                </td>
                <td>
                  <div style="display:flex; gap:4px;">
                    <button type="button" class="btn btn-secondary btn-sm js-task-schedule">Schedule</button>
                    <button type="button" class="btn btn-sm btn-danger-soft js-task-del">Del</button>
                  </div>
                </td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    const selectAll = document.getElementById("select-all-tasks");
    if (selectAll) {
      selectAll.addEventListener("change", () => {
        tasks.forEach((t) => {
          if (selectAll.checked) selectedIds.add(t.id);
          else selectedIds.delete(t.id);
        });
        renderTasks(tasks);
      });
    }

    container.querySelectorAll(".js-task-select").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const id = e.target.closest("tr").dataset.taskId;
        if (e.target.checked) selectedIds.add(id);
        else selectedIds.delete(id);
      });
    });

    container.querySelectorAll(".js-task-status").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const row = e.target.closest("tr");
        const id = row.dataset.taskId;
        const ver = Number(row.dataset.taskVersion || 1);
        try {
          if (!navigator.onLine && window.StudySync) {
            await window.StudySync.enqueueMutation({
              entity_type: "task",
              entity_id: id,
              operation: "upsert",
              payload: { status: e.target.value },
              base_version: ver,
            });
            await loadTasks();
            return;
          }
          await apiJson(`/api/v1/tasks/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ status: e.target.value }),
          });
          await loadTasks();
        } catch (err) {
          showError(err.message);
        }
      });
    });

    container.querySelectorAll(".js-task-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const row = e.target.closest("tr");
        const id = row.dataset.taskId;
        const ver = Number(row.dataset.taskVersion || 1);
        try {
          if (!navigator.onLine && window.StudySync) {
            await window.StudySync.enqueueMutation({
              entity_type: "task",
              entity_id: id,
              operation: "delete",
              payload: {},
              base_version: ver,
            });
            selectedIds.delete(id);
            await loadTasks();
            return;
          }
          await apiJson(`/api/v1/tasks/${id}`, { method: "DELETE" });
          selectedIds.delete(id);
          await loadTasks();
        } catch (err) {
          showError(err.message);
        }
      });
    });

    container.querySelectorAll(".js-task-schedule").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const row = e.target.closest("tr");
        document.getElementById("sched-task-id").value = row.dataset.taskId;
        document.getElementById("sched-task-name").textContent = row.dataset.taskTitle;
        document.getElementById("sched-date").value = window.StudyTime.localDateISO();
        schedModal.classList.remove("hidden");
      });
    });
  }

  async function downloadExport(format) {
    try {
      const params = buildFilterQuery(true);
      params.set("format", format);
      const resp = await window.StudyAuth.apiFetch(`/api/v1/tasks/export?${params.toString()}`);
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error || "Export failed.");
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = format === "pdf" ? "study_tasks.pdf" : "study_tasks.txt";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    [filterStatus, filterTrack, filterEnergy, filterPriority].forEach((el) => {
      el.addEventListener("change", () => loadTasks());
    });
    filterCategory.addEventListener("input", () => loadTasks());

    document.getElementById("export-txt-btn").addEventListener("click", () => downloadExport("txt"));
    document.getElementById("export-pdf-btn").addEventListener("click", () => downloadExport("pdf"));
    document.getElementById("sched-cancel-btn").addEventListener("click", () => schedModal.classList.add("hidden"));

    document.getElementById("add-task-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const dueDate = document.getElementById("task-due").value;
        const payload = {
          title: document.getElementById("task-title").value.trim(),
          track_slug: document.getElementById("task-track").value,
          category: document.getElementById("task-category").value.trim() || null,
          priority: Number(document.getElementById("task-priority").value),
          energy_level: document.getElementById("task-energy").value,
          estimated_minutes: document.getElementById("task-est").value || null,
          due_at: dueDate ? window.StudyTime.localDateTimeToISO(dueDate, "23:59") : null,
        };
        if (!navigator.onLine && window.StudySync) {
          await window.StudySync.enqueueMutation({
            entity_type: "task",
            entity_id: window.StudySync.uuidV4(),
            operation: "upsert",
            payload,
          });
          e.target.reset();
          await loadTasks();
          return;
        }
        await apiJson("/api/v1/tasks", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        e.target.reset();
        await loadTasks();
      } catch (err) {
        showError(err.message);
      }
    });

    window.addEventListener("study-sync-completed", () => loadTasks());

    document.getElementById("schedule-task-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const d = document.getElementById("sched-date").value;
        const st = document.getElementById("sched-start").value;
        const en = document.getElementById("sched-end").value;
        await apiJson("/api/v1/schedule-blocks", {
          method: "POST",
          body: JSON.stringify({
            task_id: document.getElementById("sched-task-id").value,
            block_kind: "planned_study",
            start_at: window.StudyTime.localDateTimeToISO(d, st),
            end_at: window.StudyTime.localDateTimeToISO(d, en),
          }),
        });
        schedModal.classList.add("hidden");
        await loadTasks();
      } catch (err) {
        showError(err.message);
      }
    });

    await loadTasks();
  });
})();
