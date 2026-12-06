/* Study Planner — Phase 3 FullCalendar Integration & Unscheduled Backlog Drawer */
(function () {
  const calEl = document.getElementById("fullcalendar-root");
  if (!calEl) return;

  const errEl = document.getElementById("calendar-error");
  const infoEl = document.getElementById("cal-event-info");
  const modalEl = document.getElementById("cal-block-modal");
  const modalTitleEl = document.getElementById("cal-modal-title");
  const deleteBtn = document.getElementById("cal-blk-delete-btn");
  const layoutEl = document.getElementById("calendar-layout");
  const drawerEl = document.getElementById("cal-unsched-drawer");
  const unschedListEl = document.getElementById("cal-unsched-list");

  let calendar = null;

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

  function getEnabledLayers() {
    const enabled = new Set();
    document.querySelectorAll(".js-cal-layer:checked").forEach((cb) => enabled.add(cb.value));
    return enabled;
  }

  function openBlockModal(opts = {}) {
    document.getElementById("cal-blk-id").value = opts.id || "";
    document.getElementById("cal-blk-title").value = opts.title || "";
    document.getElementById("cal-blk-kind").value = opts.block_kind || "planned_study";
    document.getElementById("cal-blk-energy").value = opts.energy_level || "medium";
    document.getElementById("cal-blk-date").value = opts.date || window.StudyTime.localDateISO();
    document.getElementById("cal-blk-start").value = opts.start || "09:00";
    document.getElementById("cal-blk-end").value = opts.end || "10:30";
    modalTitleEl.textContent = opts.id ? "Edit Time Block" : "Create Time Block";
    deleteBtn.classList.toggle("hidden", !opts.id);
    modalEl.classList.remove("hidden");
  }

  async function loadUnscheduledDrawer() {
    try {
      const data = await apiJson("/api/v1/tasks?pending_only=true&unscheduled=true");
      const tasks = data.tasks || [];
      if (tasks.length === 0) {
        unschedListEl.innerHTML = `<p style="color:var(--text-secondary);">No unscheduled pending tasks. <a href="/tasks" style="text-decoration:underline;">Add in Tasks</a></p>`;
        return;
      }
      unschedListEl.innerHTML = tasks
        .map(
          (t) => `
          <div class="task-row">
            <div style="min-width:0;">
              <strong>${esc(t.title)}</strong>
              <div class="card-subtitle">${esc(t.energy_level)} • ${t.estimated_minutes || 45}m ${t.due_at ? `• due ${esc(window.StudyTime.formatLocalDate(t.due_at))}` : ""}</div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm js-cal-sched-task" data-id="${esc(t.id)}" data-title="${esc(t.title)}" data-energy="${esc(t.energy_level)}" data-mins="${t.estimated_minutes || 45}">Schedule</button>
          </div>
        `
        )
        .join("");

      unschedListEl.querySelectorAll(".js-cal-sched-task").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const mins = Number(btn.dataset.mins || 45);
          const today = window.StudyTime.localDateISO();
          const start = new Date(window.StudyTime.localDateTimeToISO(today, "17:00"));
          const end = new Date(start.getTime() + mins * 60000);
          try {
            await apiJson("/api/v1/schedule-blocks", {
              method: "POST",
              body: JSON.stringify({
                task_id: btn.dataset.id,
                title: btn.dataset.title,
                energy_level: btn.dataset.energy || "medium",
                start_at: start.toISOString(),
                end_at: end.toISOString(),
              }),
            });
            await Promise.all([loadUnscheduledDrawer(), calendar ? calendar.refetchEvents() : Promise.resolve()]);
          } catch (err) {
            showError(err.message);
          }
        });
      });
    } catch (err) {
      showError(err.message);
    }
  }

  function initCalendar() {
    if (!window.FullCalendar || !window.FullCalendar.Calendar) {
      showError("FullCalendar bundle failed to load.");
      return;
    }

    const initialView = window.innerWidth < 768 ? "timeGridDay" : "timeGridWeek";
    calendar = new window.FullCalendar.Calendar(calEl, {
      initialView,
      timeZone: "local",
      height: "auto",
      nowIndicator: true,
      editable: true,
      selectable: true,
      headerToolbar: {
        left: "prev,next today",
        center: "title",
        right: "dayGridMonth,timeGridWeek,timeGridDay",
      },
      events: async (fetchInfo, successCallback, failureCallback) => {
        try {
          const qs = new URLSearchParams({
            start: fetchInfo.startStr,
            end: fetchInfo.endStr,
          });
          const data = await apiJson(`/api/v1/calendar/events?${qs.toString()}`);
          const enabled = getEnabledLayers();
          const filtered = (data.events || []).filter((ev) => {
            const layer = ev.extendedProps && ev.extendedProps.layer;
            return !layer || enabled.has(layer);
          });
          successCallback(filtered);
        } catch (err) {
          showError(err.message);
          failureCallback(err);
        }
      },
      select: (selectionInfo) => {
        const datePart = window.StudyTime.localDateISO(selectionInfo.start);
        const startHHMM = selectionInfo.allDay ? "09:00" : window.StudyTime.localHHMM(selectionInfo.start);
        const endHHMM = selectionInfo.allDay
          ? "10:30"
          : window.StudyTime.localHHMM(
              selectionInfo.end || new Date(selectionInfo.start.getTime() + 5400000)
            );
        openBlockModal({ date: datePart, start: startHHMM, end: endHHMM });
      },
      eventDrop: async (info) => {
        const props = info.event.extendedProps || {};
        if (props.layer !== "schedule_block") {
          info.revert();
          return;
        }
        try {
          await apiJson(`/api/v1/schedule-blocks/${props.record_id}`, {
            method: "PATCH",
            body: JSON.stringify({
              start_at: info.event.start.toISOString(),
              end_at: (info.event.end || new Date(info.event.start.getTime() + 3600000)).toISOString(),
            }),
          });
        } catch (err) {
          showError(err.message);
          info.revert();
        }
      },
      eventResize: async (info) => {
        const props = info.event.extendedProps || {};
        if (props.layer !== "schedule_block") {
          info.revert();
          return;
        }
        try {
          await apiJson(`/api/v1/schedule-blocks/${props.record_id}`, {
            method: "PATCH",
            body: JSON.stringify({
              start_at: info.event.start.toISOString(),
              end_at: info.event.end.toISOString(),
            }),
          });
        } catch (err) {
          showError(err.message);
          info.revert();
        }
      },
      eventClick: (info) => {
        const props = info.event.extendedProps || {};
        if (props.layer === "schedule_block") {
          const startDt = info.event.start;
          const endDt = info.event.end || new Date(startDt.getTime() + 3600000);
          openBlockModal({
            id: props.record_id,
            title: info.event.title,
            block_kind: props.block_kind,
            energy_level: props.energy_level,
            date: window.StudyTime.localDateISO(startDt),
            start: window.StudyTime.localHHMM(startDt),
            end: window.StudyTime.localHHMM(endDt),
          });
          return;
        }

        infoEl.classList.remove("hidden");
        infoEl.innerHTML = `<strong>${esc(info.event.title)}</strong> (${esc(props.layer)}) — <a href="${props.layer === "task_deadline" ? "/tasks" : props.layer === "revision_due" ? "/revisions" : "/workspace/college"}" style="text-decoration:underline;">Open module →</a>`;
      },
    });

    calendar.render();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    document.querySelectorAll(".js-cal-layer").forEach((cb) => {
      cb.addEventListener("change", () => calendar && calendar.refetchEvents());
    });

    document.getElementById("toggle-unsched-drawer-btn").addEventListener("click", () => {
      drawerEl.classList.toggle("hidden");
      layoutEl.classList.toggle("drawer-collapsed");
      if (calendar) calendar.updateSize();
    });

    document.getElementById("open-new-block-btn").addEventListener("click", () => openBlockModal());
    document.getElementById("cal-modal-close").addEventListener("click", () => modalEl.classList.add("hidden"));

    document.getElementById("cal-block-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const blkId = document.getElementById("cal-blk-id").value;
        const d = document.getElementById("cal-blk-date").value;
        const payload = {
          title: document.getElementById("cal-blk-title").value.trim(),
          block_kind: document.getElementById("cal-blk-kind").value,
          energy_level: document.getElementById("cal-blk-energy").value,
          start_at: window.StudyTime.localDateTimeToISO(d, document.getElementById("cal-blk-start").value),
          end_at: window.StudyTime.localDateTimeToISO(d, document.getElementById("cal-blk-end").value),
        };
        if (blkId) {
          await apiJson(`/api/v1/schedule-blocks/${blkId}`, {
            method: "PATCH",
            body: JSON.stringify(payload),
          });
        } else {
          await apiJson("/api/v1/schedule-blocks", {
            method: "POST",
            body: JSON.stringify(payload),
          });
        }
        modalEl.classList.add("hidden");
        await Promise.all([loadUnscheduledDrawer(), calendar.refetchEvents()]);
      } catch (err) {
        showError(err.message);
      }
    });

    deleteBtn.addEventListener("click", async () => {
      const blkId = document.getElementById("cal-blk-id").value;
      if (!blkId) return;
      try {
        await apiJson(`/api/v1/schedule-blocks/${blkId}`, { method: "DELETE" });
        modalEl.classList.add("hidden");
        await Promise.all([loadUnscheduledDrawer(), calendar.refetchEvents()]);
      } catch (err) {
        showError(err.message);
      }
    });

    initCalendar();
    await loadUnscheduledDrawer();
  });
})();
