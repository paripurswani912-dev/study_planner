/* Study Planner — Phase 5 Resource Library (OneNote 3-Panel) */
(function () {
  const shellEl = document.getElementById("workspace-shell");
  const listEl = document.getElementById("resources-list");
  if (!shellEl || !listEl) return;

  const errEl = document.getElementById("res-error");
  const headingEl = document.getElementById("res-heading");
  const typeFilter = document.getElementById("res-type-filter");
  const searchInput = document.getElementById("res-search-input");
  const addForm = document.getElementById("add-resource-form");
  const trackSelect = document.getElementById("res-track");
  const subjectSelect = document.getElementById("res-subject");

  let activeFolder = "all";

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

  async function loadSubjectOptions() {
    try {
      const data = await apiJson(`/api/v1/subjects?track_slug=${encodeURIComponent(trackSelect.value)}`);
      subjectSelect.innerHTML =
        `<option value="">-- Any --</option>` +
        (data.subjects || []).map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
    } catch (_) {
      subjectSelect.innerHTML = `<option value="">-- Any --</option>`;
    }
  }

  async function loadResources() {
    try {
      const params = new URLSearchParams();
      if (activeFolder === "favorites") params.set("favorites_only", "true");
      else if (activeFolder.startsWith("track:")) params.set("track_slug", activeFolder.slice(6));
      if (typeFilter.value) params.set("resource_type", typeFilter.value);
      if (searchInput.value.trim()) params.set("q", searchInput.value.trim());

      const data = await apiJson(`/api/v1/resources?${params.toString()}`);
      renderResources(data.resources || []);
    } catch (err) {
      showError(err.message);
    }
  }

  function renderResources(items) {
    if (items.length === 0) {
      listEl.innerHTML = `<p style="color:var(--text-secondary);">No resources in this folder yet. Click "+ Add Resource" to save links, notes, or files.</p>`;
      return;
    }
    listEl.innerHTML = items
      .map(
        (r) => `
        <div class="rotation-row" style="align-items:flex-start; margin-bottom:8px;" data-id="${esc(r.id)}">
          <div style="flex:1; min-width:0;">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <strong>${esc(r.title)}</strong>
              <span class="pill pill-blue">${esc(r.resource_type)}</span>
              ${r.track_name ? `<span class="pill pill-neutral">${esc(r.track_name)}</span>` : ""}
              ${r.subject_name ? `<span class="pill pill-petal">${esc(r.subject_name)}</span>` : ""}
            </div>
            ${r.external_url ? `<div style="margin-top:4px;"><a href="${esc(r.external_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--color-indigo); text-decoration:underline;">${esc(r.external_url)}</a></div>` : ""}
            ${r.markdown_content ? `<pre style="white-space:pre-wrap; font-family:inherit; margin:6px 0 0; color:var(--text-secondary);">${esc(r.markdown_content)}</pre>` : ""}
            ${r.has_file ? `<div class="card-subtitle" style="margin-top:4px;">File: ${esc(r.original_filename)} (${Math.max(1, Math.round((r.file_size_bytes || 0) / 1024))} KB)</div>` : ""}
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-secondary btn-sm js-res-fav">${r.is_favorite ? "★ Fav" : "☆ Fav"}</button>
            ${r.has_file ? `<button type="button" class="btn btn-primary btn-sm js-res-dl" data-fname="${esc(r.original_filename || "file")}">Download</button>` : ""}
            <button type="button" class="btn btn-danger-soft btn-sm js-res-del">Del</button>
          </div>
        </div>
      `
      )
      .join("");

    listEl.querySelectorAll(".js-res-fav").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const id = e.target.closest(".rotation-row").dataset.id;
        const isCurrentlyFav = btn.textContent.includes("★");
        await apiJson(`/api/v1/resources/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_favorite: !isCurrentlyFav }),
        });
        await loadResources();
      });
    });

    listEl.querySelectorAll(".js-res-dl").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const id = e.target.closest(".rotation-row").dataset.id;
        const resp = await window.StudyAuth.apiFetch(`/api/v1/resources/${id}/download`);
        if (!resp.ok) {
          showError("Download failed.");
          return;
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = btn.dataset.fname || "resource";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      });
    });

    listEl.querySelectorAll(".js-res-del").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        const id = e.target.closest(".rotation-row").dataset.id;
        await apiJson(`/api/v1/resources/${id}`, { method: "DELETE" });
        await loadResources();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const user = await window.StudyAuth.ensureAuthenticated();
    if (!user) return;

    document.querySelectorAll("#res-folder-list .mid-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#res-folder-list .mid-item").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        activeFolder = btn.dataset.folder;
        headingEl.textContent = btn.textContent.trim();
        shellEl.classList.add("mobile-detail-open");
        loadResources();
      });
    });

    document.getElementById("res-mobile-back").addEventListener("click", () => {
      shellEl.classList.remove("mobile-detail-open");
    });

    document.getElementById("toggle-add-res-btn").addEventListener("click", () => {
      addForm.classList.toggle("hidden");
    });
    trackSelect.addEventListener("change", () => loadSubjectOptions());
    typeFilter.addEventListener("change", () => loadResources());
    searchInput.addEventListener("input", () => loadResources());

    addForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const fileEl = document.getElementById("res-file");
        const hasFile = fileEl.files && fileEl.files.length > 0;
        if (hasFile) {
          const fd = new FormData();
          fd.append("title", document.getElementById("res-title").value.trim());
          fd.append("resource_type", document.getElementById("res-type").value);
          fd.append("track_slug", trackSelect.value);
          if (subjectSelect.value) fd.append("subject_id", subjectSelect.value);
          if (document.getElementById("res-url").value.trim()) fd.append("external_url", document.getElementById("res-url").value.trim());
          if (document.getElementById("res-markdown").value.trim()) fd.append("markdown_content", document.getElementById("res-markdown").value.trim());
          if (document.getElementById("res-tags").value.trim()) fd.append("tags", document.getElementById("res-tags").value.trim());
          fd.append("file", fileEl.files[0]);
          const resp = await window.StudyAuth.apiFetch("/api/v1/resources", { method: "POST", body: fd });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok) throw new Error(data.error || "Upload failed.");
        } else {
          await apiJson("/api/v1/resources", {
            method: "POST",
            body: JSON.stringify({
              title: document.getElementById("res-title").value.trim(),
              resource_type: document.getElementById("res-type").value,
              track_slug: trackSelect.value,
              subject_id: subjectSelect.value || null,
              external_url: document.getElementById("res-url").value.trim() || null,
              markdown_content: document.getElementById("res-markdown").value.trim() || null,
              tags: document.getElementById("res-tags").value
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
            }),
          });
        }
        addForm.reset();
        addForm.classList.add("hidden");
        await loadResources();
      } catch (err) {
        showError(err.message);
      }
    });

    await Promise.all([loadSubjectOptions(), loadResources()]);
  });
})();
