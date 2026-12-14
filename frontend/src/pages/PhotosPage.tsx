import React, { useEffect, useMemo, useState } from "react";
import { api, PhotoItem } from "../api";
import { compressImageFile } from "../utils/imageCompress";

function formatDateGroup(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  if (sameDay(d, now)) return "Today";
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(d, yesterday)) return "Yesterday";
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function PhotosPage({ embedded = false }: { embedded?: boolean }) {
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [cleanupMsg, setCleanupMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      setPhotos(await api.listPhotos());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load photos");
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const onUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const raw = e.target.files?.[0];
    e.target.value = "";
    if (!raw) return;
    setBusy(true);
    setError(null);
    try {
      const compressed = await compressImageFile(raw, 2000, 0.85);
      const created = await api.uploadPhoto(compressed);
      setPhotos((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  const onDelete = async (p: PhotoItem) => {
    setError(null);
    const linked = p.linked_post_count || 0;
    if (linked > 0) {
      if (!window.confirm(`This photo is used in ${linked} post(s). Delete the photo and linked post(s)?`)) {
        return;
      }
      try {
        await api.deletePhoto(p.id, true);
        setPhotos((prev) => prev.filter((item) => item.id !== p.id));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Delete failed");
      }
      return;
    }
    try {
      await api.deletePhoto(p.id, false);
      setPhotos((prev) => prev.filter((item) => item.id !== p.id));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Delete failed";
      if (msg.includes("existing post")) {
        if (window.confirm("This photo is used in an existing post. Delete the photo and that post?")) {
          await api.deletePhoto(p.id, true);
          setPhotos((prev) => prev.filter((item) => item.id !== p.id));
        }
      } else {
        setError(msg);
      }
    }
  };

  const onCleanupOld = async () => {
    setError(null);
    setCleanupMsg(null);
    try {
      const res = await api.cleanupPhotos(30);
      setCleanupMsg(
        res.deleted_count > 0
          ? `Removed ${res.deleted_count} unused old photo(s).`
          : "No unused photos older than 30 days."
      );
      if (res.deleted_count > 0) void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cleanup failed");
    }
  };

  const grouped = useMemo(() => {
    const map = new Map<string, PhotoItem[]>();
    for (const p of photos) {
      const g = formatDateGroup(p.created_at);
      const arr = map.get(g) || [];
      arr.push(p);
      map.set(g, arr);
    }
    return Array.from(map.entries());
  }, [photos]);

  return (
    <div className={embedded ? "" : "page-container"}>
      {!embedded && <h2>Photo Library</h2>}
      {error && <div className="error-box">{error}</div>}
      {cleanupMsg && (
        <div className="card" style={{ background: "var(--primary-soft)", color: "var(--primary)" }}>
          {cleanupMsg}
        </div>
      )}
      <div className="card" style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
        <label className="upload-btn" style={{ flex: 1 }}>
          {busy ? "Uploading & optimizing..." : "+ Take or Upload Product Photo (max 10 MB)"}
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={onUpload} disabled={busy} />
        </label>
        <button type="button" className="btn btn-sm" onClick={onCleanupOld}>
          Clean Up Unused (30d+)
        </button>
      </div>

      {grouped.map(([groupLabel, items]) => (
        <div key={groupLabel} style={{ marginBottom: "1rem" }}>
          <h3 style={{ fontSize: "0.95rem", color: "var(--text-muted)", marginBottom: "0.5rem" }}>
            {groupLabel}
          </h3>
          <div className="photo-grid">
            {items.map((p) => (
              <div key={p.id} className="card" style={{ padding: "0.5rem", contentVisibility: "auto" }}>
                <img
                  src={p.url}
                  alt={p.original_filename}
                  loading="lazy"
                  decoding="async"
                  width={200}
                  height={140}
                  style={{ width: "100%", height: 140, objectFit: "cover", borderRadius: 6 }}
                />
                <div style={{ fontSize: "0.78rem", margin: "0.35rem 0", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {p.original_filename} ({p.width}x{p.height})
                </div>
                {(p.linked_post_count || 0) > 0 && (
                  <div style={{ fontSize: "0.75rem", color: "var(--primary)", fontWeight: 600, marginBottom: "0.35rem" }}>
                    Used in {p.linked_post_count} post{p.linked_post_count === 1 ? "" : "s"}
                  </div>
                )}
                <button className="btn btn-sm btn-danger" style={{ width: "100%" }} onClick={() => onDelete(p)}>
                  Delete
                </button>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
