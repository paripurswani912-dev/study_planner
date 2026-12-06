/* Study Planner — Phase 7 IndexedDB Cache & Outbox Sync Engine */
(function () {
  const DB_NAME = "study_planner_db";
  const DB_VERSION = 1;
  const STORE_RECORDS = "records";
  const STORE_OUTBOX = "outbox";
  const STORE_META = "meta";

  let dbPromise = null;
  let syncInProgress = false;

  function openDb() {
    if (!("indexedDB" in window)) {
      return Promise.resolve(null);
    }
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_RECORDS)) {
          const recStore = db.createObjectStore(STORE_RECORDS, { keyPath: "store_key" });
          recStore.createIndex("by_type", "entity_type", { unique: false });
        }
        if (!db.objectStoreNames.contains(STORE_OUTBOX)) {
          db.createObjectStore(STORE_OUTBOX, { keyPath: "client_mutation_id" });
        }
        if (!db.objectStoreNames.contains(STORE_META)) {
          db.createObjectStore(STORE_META, { keyPath: "key" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbPromise;
  }

  function uuidV4() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  async function idbGetAll(storeName) {
    const db = await openDb();
    if (!db) return [];
    return new Promise((resolve, reject) => {
      const tx = db.transaction(storeName, "readonly");
      const req = tx.objectStore(storeName).getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => reject(req.error);
    });
  }

  async function idbGetByType(entityType) {
    const db = await openDb();
    if (!db) return [];
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_RECORDS, "readonly");
      const idx = tx.objectStore(STORE_RECORDS).index("by_type");
      const req = idx.getAll(entityType);
      req.onsuccess = () => resolve((req.result || []).map((r) => r.data));
      req.onerror = () => reject(req.error);
    });
  }

  async function idbGetMeta(key) {
    const db = await openDb();
    if (!db) return null;
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_META, "readonly");
      const req = tx.objectStore(STORE_META).get(key);
      req.onsuccess = () => resolve(req.result ? req.result.value : null);
      req.onerror = () => reject(req.error);
    });
  }

  async function idbSetMeta(key, value) {
    const db = await openDb();
    if (!db) return;
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_META, "readwrite");
      tx.objectStore(STORE_META).put({ key, value });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  async function applyChangesToCache(changes) {
    const db = await openDb();
    if (!db || !changes) return;
    const typeMap = {
      subjects: "subject",
      topics: "topic",
      tasks: "task",
      daily_plans: "daily_plan",
      schedule_blocks: "schedule_block",
      study_sessions: "study_session",
      resources: "resource",
    };
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_RECORDS, "readwrite");
      const store = tx.objectStore(STORE_RECORDS);
      Object.entries(typeMap).forEach(([pluralKey, entityType]) => {
        const items = changes[pluralKey] || [];
        items.forEach((item) => {
          const storeKey = `${entityType}:${item.id}`;
          if (item.deleted) {
            store.delete(storeKey);
          } else {
            store.put({ store_key: storeKey, entity_type: entityType, id: item.id, data: item });
          }
        });
      });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  async function cacheSingleRecord(entityType, record, deleted = false) {
    const db = await openDb();
    if (!db || !record || !record.id) return;
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE_RECORDS, "readwrite");
      const store = tx.objectStore(STORE_RECORDS);
      const storeKey = `${entityType}:${record.id}`;
      if (deleted) store.delete(storeKey);
      else store.put({ store_key: storeKey, entity_type: entityType, id: record.id, data: record });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  async function enqueueMutation({ entity_type, entity_id, operation = "upsert", payload = {}, base_version = null }) {
    const db = await openDb();
    const id = entity_id || uuidV4();
    const mutation = {
      client_mutation_id: uuidV4(),
      entity_type,
      entity_id: id,
      operation,
      payload,
      base_version,
      client_updated_at: new Date().toISOString(),
      queued_at: Date.now(),
    };
    if (db) {
      await new Promise((resolve, reject) => {
        const tx = db.transaction(STORE_OUTBOX, "readwrite");
        tx.objectStore(STORE_OUTBOX).put(mutation);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
      await cacheSingleRecord(
        entity_type,
        Object.assign({ id, version: base_version || 1 }, payload, { _pending_sync: true }),
        operation === "delete"
      );
    }
    await emitStatus();
    if (navigator.onLine) {
      await flushOutbox();
    }
    return mutation;
  }

  async function flushOutbox() {
    if (!navigator.onLine || syncInProgress) return { flushed: 0, conflicts: [] };
    const outbox = (await idbGetAll(STORE_OUTBOX)).sort((a, b) => a.queued_at - b.queued_at);
    if (outbox.length === 0) return { flushed: 0, conflicts: [] };

    syncInProgress = true;
    const conflicts = [];
    try {
      const resp = await window.StudyAuth.apiFetch("/api/v1/sync/push", {
        method: "POST",
        body: JSON.stringify({
          device_id: window.StudyAuth.getDeviceId(),
          mutations: outbox,
        }),
      });
      if (!resp.ok) return { flushed: 0, conflicts };
      const data = await resp.json();
      const results = data.results || [];
      const db = await openDb();
      const processedIds = [];

      for (const res of results) {
        if (res.status === "applied" || res.status === "duplicate" || res.status === "conflict") {
          processedIds.push(res.client_mutation_id);
        }
        if (res.server_record && res.entity_type) {
          await cacheSingleRecord(res.entity_type, res.server_record, Boolean(res.server_record.deleted));
        }
        if (res.status === "conflict") {
          conflicts.push(res);
        }
      }

      if (db && processedIds.length > 0) {
        await new Promise((resolve, reject) => {
          const tx = db.transaction(STORE_OUTBOX, "readwrite");
          const store = tx.objectStore(STORE_OUTBOX);
          processedIds.forEach((cid) => store.delete(cid));
          tx.oncomplete = () => resolve();
          tx.onerror = () => reject(tx.error);
        });
      }

      if (conflicts.length > 0) {
        const prev = (await idbGetMeta("conflicts")) || [];
        await idbSetMeta("conflicts", prev.concat(conflicts).slice(-10));
      }
      await emitStatus();
      return { flushed: processedIds.length, conflicts };
    } catch (_) {
      return { flushed: 0, conflicts };
    } finally {
      syncInProgress = false;
    }
  }

  async function pullUpdates() {
    if (!navigator.onLine) return null;
    const since = await idbGetMeta("last_pull_at");
    const qs = since ? `?since=${encodeURIComponent(since)}` : "";
    try {
      const resp = await window.StudyAuth.apiFetch(`/api/v1/sync/pull${qs}`);
      if (!resp.ok) return null;
      const data = await resp.json();
      await applyChangesToCache(data.changes);
      await idbSetMeta("last_pull_at", data.server_now);
      await emitStatus();
      return data;
    } catch (_) {
      return null;
    }
  }

  async function syncNow() {
    await flushOutbox();
    const pulled = await pullUpdates();
    window.dispatchEvent(new CustomEvent("study-sync-completed"));
    return pulled;
  }

  async function getStatus() {
    const outbox = await idbGetAll(STORE_OUTBOX);
    const conflicts = (await idbGetMeta("conflicts")) || [];
    const lastPullAt = await idbGetMeta("last_pull_at");
    return {
      online: navigator.onLine,
      pendingCount: outbox.length,
      conflictCount: conflicts.length,
      lastPullAt,
    };
  }

  async function emitStatus() {
    const status = await getStatus();
    window.dispatchEvent(new CustomEvent("study-sync-status", { detail: status }));
    return status;
  }

  async function clearConflicts() {
    await idbSetMeta("conflicts", []);
    await emitStatus();
  }

  window.StudySync = {
    uuidV4,
    enqueueMutation,
    flushOutbox,
    pullUpdates,
    syncNow,
    getCachedByType: idbGetByType,
    getStatus,
    clearConflicts,
  };

  window.addEventListener("online", () => {
    emitStatus();
    syncNow();
  });
  window.addEventListener("offline", () => {
    emitStatus();
  });
})();
