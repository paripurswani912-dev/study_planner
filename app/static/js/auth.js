/* Study Planner — Auth Session & Token Refresh Client */
(function () {
  const DEVICE_ID_KEY = "sp_device_id";
  const ACCESS_TOKEN_KEY = "sp_access_token";

  function generateUuidV4() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      const v = c === "x" ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function getDeviceId() {
    let id = localStorage.getItem(DEVICE_ID_KEY);
    if (!id) {
      id = generateUuidV4();
      localStorage.setItem(DEVICE_ID_KEY, id);
    }
    return id;
  }

  function getDefaultDeviceName() {
    const ua = navigator.userAgent || "";
    const isMobile = /Android|iPhone|iPad|Mobile/i.test(ua);
    const os = /Windows/i.test(ua)
      ? "Windows"
      : /Mac OS/i.test(ua)
      ? "macOS"
      : /Android/i.test(ua)
      ? "Android"
      : /iPhone|iPad/i.test(ua)
      ? "iOS"
      : /Linux/i.test(ua)
      ? "Linux"
      : "Device";
    return `${os} ${isMobile ? "Mobile PWA" : "Browser"}`;
  }

  function getAccessToken() {
    return sessionStorage.getItem(ACCESS_TOKEN_KEY);
  }

  function setAccessToken(token) {
    if (token) {
      sessionStorage.setItem(ACCESS_TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(ACCESS_TOKEN_KEY);
    }
  }

  async function refreshSession() {
    const resp = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
    });
    if (!resp.ok) {
      setAccessToken(null);
      return null;
    }
    const data = await resp.json();
    setAccessToken(data.access_token);
    return data;
  }

  async function apiFetch(url, options = {}) {
    let token = getAccessToken();
    if (!token) {
      const refreshed = await refreshSession();
      token = refreshed ? refreshed.access_token : null;
    }

    const headers = Object.assign({}, options.headers || {});
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    let resp = await fetch(url, Object.assign({}, options, { headers, credentials: "same-origin" }));
    if (resp.status === 401) {
      const refreshed = await refreshSession();
      if (refreshed && refreshed.access_token) {
        headers["Authorization"] = `Bearer ${refreshed.access_token}`;
        resp = await fetch(url, Object.assign({}, options, { headers, credentials: "same-origin" }));
      }
    }
    return resp;
  }

  async function ensureAuthenticated() {
    const resp = await apiFetch("/api/v1/auth/me");
    if (!resp.ok) {
      window.location.href = "/login";
      return null;
    }
    const data = await resp.json();
    return data.user;
  }

  async function logout() {
    await fetch("/api/v1/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {},
    });
    setAccessToken(null);
    window.location.href = "/login";
  }

  window.StudyAuth = {
    getDeviceId,
    getDefaultDeviceName,
    getAccessToken,
    setAccessToken,
    refreshSession,
    apiFetch,
    ensureAuthenticated,
    logout,
  };
})();
