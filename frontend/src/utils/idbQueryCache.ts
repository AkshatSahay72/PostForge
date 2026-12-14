import { QueryClient } from "@tanstack/react-query";

const DB_NAME = "postforge_cache";
const STORE_NAME = "kv";
const CACHE_KEY = "query_cache_v1";
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("No IndexedDB"));
      return;
    }
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE_NAME)) {
        req.result.createObjectStore(STORE_NAME);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function restoreQueryCache(client: QueryClient): Promise<void> {
  try {
    const db = await openDb();
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).get(CACHE_KEY);
    const entry = await new Promise<{ ts: number; data: Array<{ key: unknown[]; data: unknown }> } | undefined>(
      (resolve) => {
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(undefined);
      },
    );
    if (!entry || Date.now() - entry.ts > MAX_AGE_MS) return;
    for (const item of entry.data) {
      if (item.data !== undefined) {
        client.setQueryData(item.key, item.data, { updatedAt: entry.ts });
      }
    }
  } catch {
    // Best-effort offline cache
  }
}

export async function saveQueryCache(client: QueryClient): Promise<void> {
  try {
    const queries = client.getQueryCache().getAll();
    const serializable = queries
      .filter((q) => q.state.status === "success" && q.state.data !== undefined)
      .slice(0, 30)
      .map((q) => ({ key: [...q.queryKey], data: q.state.data }));
    const db = await openDb();
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put({ ts: Date.now(), data: serializable }, CACHE_KEY);
  } catch {
    // Ignore storage quota errors
  }
}
