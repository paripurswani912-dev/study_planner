/* Study Planner — Shell UI, Auth Pages, Local Time Helpers & Three-Panel Drill-Down */
(function () {
  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function localDateISO(input) {
    const d = input instanceof Date ? input : input ? new Date(input) : new Date();
    if (Number.isNaN(d.getTime())) return "";
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  }

  function localHHMM(input) {
    const d = input instanceof Date ? input : new Date(input);
    if (Number.isNaN(d.getTime())) return "";
    return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }

  function localDateTimeToISO(dateStr, timeStr) {
    const [y, m, d] = String(dateStr).split("-").map(Number);
    const [hh, mm] = String(timeStr || "00:00").split(":").map(Number);
    const dt = new Date(y, m - 1, d, hh || 0, mm || 0, 0, 0);
    return dt.toISOString();
  }

  function formatLocalTime(isoStr) {
    return isoStr ? localHHMM(isoStr) : "";
  }

  function formatLocalDate(isoStr) {
    return isoStr ? localDateISO(isoStr) : "";
  }

  function formatLocalDateTime(isoStr) {
    if (!isoStr) return "";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return "";
    return `${localDateISO(d)} ${localHHMM(d)}`;
  }

  window.StudyTime = {
    localDateISO,
    localHHMM,
    localDateTimeToISO,
    formatLocalTime,
    formatLocalDate,
    formatLocalDateTime,
  };

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }

  function showBanner(el, message) {
    if (!el) return;
    el.textContent = message;
    el.classList.add("visible");
  }

  function hideBanner(el) {
    if (!el) return;
    el.textContent = "";
    el.classList.remove("visible");
  }

  function initAuthForms() {
    const loginForm = document.getElementById("login-form");
    if (loginForm) {
      const deviceInput = document.getElementById("device_name");
      if (deviceInput && !deviceInput.value) {
        deviceInput.value = window.StudyAuth.getDefaultDeviceName();
      }
      loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const errEl = document.getElementById("auth-error");
        hideBanner(errEl);
        const payload = {
          identifier: document.getElementById("identifier").value.trim(),
          password: document.getElementById("password").value,
          device_name: (deviceInput && deviceInput.value.trim()) || window.StudyAuth.getDefaultDeviceName(),
          device_id: window.StudyAuth.getDeviceId(),
        };
        const resp = await fetch("/api/v1/auth/login", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          showBanner(errEl, data.error || "Sign-in failed.");
          return;
        }
        window.StudyAuth.setAccessToken(data.access_token);
        window.location.href = "/dashboard";
      });
    }

    const registerForm = document.getElementById("register-form");
    if (registerForm) {
      const deviceInput = document.getElementById("device_name");
      if (deviceInput && !deviceInput.value) {
        deviceInput.value = window.StudyAuth.getDefaultDeviceName();
      }
      registerForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const errEl = document.getElementById("auth-error");
        hideBanner(errEl);
        const payload = {
          display_name: document.getElementById("display_name").value.trim(),
          username: document.getElementById("username").value.trim(),
          email: document.getElementById("email").value.trim(),
          password: document.getElementById("password").value,
          device_name: (deviceInput && deviceInput.value.trim()) || window.StudyAuth.getDefaultDeviceName(),
          device_id: window.StudyAuth.getDeviceId(),
        };
        const resp = await fetch("/api/v1/auth/register", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          showBanner(errEl, data.error || "Registration failed.");
          return;
        }
        window.StudyAuth.setAccessToken(data.access_token);
        window.location.href = "/dashboard";
      });
    }
  }

  function initAppShell() {
    const shell = document.getElementById("app-shell");
    if (!shell) return;

    window.StudyAuth.ensureAuthenticated().then((user) => {
      if (!user) return;
      const nameEl = document.getElementById("sidebar-user-name");
      const metaEl = document.getElementById("sidebar-user-meta");
      if (nameEl) nameEl.textContent = user.display_name || user.username;
      if (metaEl) metaEl.textContent = `${user.daily_study_goal_minutes}m daily goal`;
      startTopnavTimerSync();
      if (window.StudySync) {
        window.StudySync.syncNow();
      }
    });

    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", () => window.StudyAuth.logout());
    }

    const moreToggle = document.getElementById("mobile-more-btn");
    const moreSheet = document.getElementById("mobile-more-sheet");
    if (moreToggle && moreSheet) {
      moreToggle.addEventListener("click", () => {
        moreSheet.classList.toggle("open");
      });
      document.addEventListener("click", (e) => {
        if (!moreSheet.contains(e.target) && !moreToggle.contains(e.target)) {
          moreSheet.classList.remove("open");
        }
      });
    }

    const workspaceShell = document.getElementById("workspace-shell");
    if (workspaceShell && workspaceShell.dataset.dynamic !== "true") {
      const midItems = workspaceShell.querySelectorAll(".mid-item");
      const detailTitle = document.getElementById("workspace-detail-title");
      const detailMeta = document.getElementById("workspace-detail-meta");
      const backBtn = document.getElementById("mobile-back-btn");

      midItems.forEach((btn) => {
        btn.addEventListener("click", () => {
          midItems.forEach((item) => item.classList.remove("active"));
          btn.classList.add("active");
          if (detailTitle) detailTitle.textContent = btn.dataset.label || "Section";
          if (detailMeta) detailMeta.textContent = btn.dataset.meta || "";
          workspaceShell.classList.add("mobile-detail-open");
        });
      });

      if (backBtn) {
        backBtn.addEventListener("click", () => {
          workspaceShell.classList.remove("mobile-detail-open");
        });
      }
    }
  }

  function formatHHMMSS(totalSeconds) {
    const secs = Math.max(0, Math.floor(totalSeconds || 0));
    const h = String(Math.floor(secs / 3600)).padStart(2, "0");
    const m = String(Math.floor((secs % 3600) / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function startTopnavTimerSync() {
    const pill = document.getElementById("topnav-timer-pill");
    if (!pill) return;

    let activeSession = null;
    let syncedAtMs = Date.now();

    function renderPill() {
      if (!activeSession) {
        pill.textContent = "00:00:00 • Timer";
        pill.classList.remove("is-running", "is-paused");
        return;
      }
      const drift =
        activeSession.status === "running"
          ? Math.max(0, Math.floor((Date.now() - syncedAtMs) / 1000))
          : 0;
      const elapsed = (activeSession.effective_elapsed_seconds || 0) + drift;
      let displaySecs = elapsed;
      if (activeSession.mode === "countdown" && activeSession.planned_duration_seconds) {
        displaySecs = Math.max(0, activeSession.planned_duration_seconds - elapsed);
      }
      const tag = activeSession.status === "running" ? "Live" : "Paused";
      pill.textContent = `${formatHHMMSS(displaySecs)} • ${tag}`;
      pill.classList.toggle("is-running", activeSession.status === "running");
      pill.classList.toggle("is-paused", activeSession.status === "paused");
    }

    async function pollActive() {
      try {
        const resp = await window.StudyAuth.apiFetch("/api/v1/sessions/active");
        if (!resp.ok) return;
        const data = await resp.json();
        activeSession = data.session || null;
        syncedAtMs = Date.now();
        renderPill();
      } catch (_) {
        // Ignore transient network errors in header poll
      }
    }

    window.addEventListener("study-timer-changed", () => pollActive());
    pollActive();
    setInterval(renderPill, 1000);
    setInterval(pollActive, 20000);
  }

  function updateSyncIndicator(status) {
    const netPill = document.getElementById("network-status-pill");
    const syncText = document.getElementById("sync-status-text");
    const syncDot = document.getElementById("sync-status-dot");
    if (!status) return;
    if (netPill) {
      netPill.textContent = status.online ? "Online" : "Offline";
      netPill.className = status.online ? "pill pill-blue" : "pill pill-blush";
    }
    if (syncText) {
      if (!status.online) {
        syncText.textContent = status.pendingCount
          ? `Offline • ${status.pendingCount} queued`
          : "Offline • Cached Mode";
      } else if (status.pendingCount > 0) {
        syncText.textContent = `Syncing ${status.pendingCount} change(s)...`;
      } else if (status.conflictCount > 0) {
        syncText.textContent = `${status.conflictCount} sync conflict(s)`;
      } else {
        syncText.textContent = "PostgreSQL Synced";
      }
    }
    if (syncDot) {
      syncDot.style.backgroundColor = !status.online
        ? "var(--color-powder-blush)"
        : status.conflictCount > 0
        ? "var(--color-powder-petal)"
        : "var(--color-powder-blue)";
    }
  }

  window.addEventListener("study-sync-status", (e) => updateSyncIndicator(e.detail));

  document.addEventListener("DOMContentLoaded", () => {
    initAuthForms();
    initAppShell();
  });
})();
