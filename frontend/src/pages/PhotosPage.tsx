import React, { useEffect, useState } from "react";
import { api, PhotoItem } from "../api";

export function PhotosPage({ embedded = false }: { embedded?: boolean }) {
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [busy, setBusy] = useState(false);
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
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.uploadPhoto(file);
      setPhotos((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  const onDelete = async (id: string) => {
    setError(null);
    try {
      await api.deletePhoto(id);
      setPhotos((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  return (
    <div className={embedded ? "" : "page-container"}>
      {!embedded && <h2>Photo Library</h2>}
      {error && <div className="error-box">{error}</div>}
      <div className="card">
        <label className="upload-btn">
          {busy ? "Uploading & optimizing..." : "+ Take or Upload Product Photo (max 10 MB)"}
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={onUpload} disabled={busy} />
        </label>
      </div>

      <div className="photo-grid">
        {photos.map((p) => (
          <div key={p.id} className="card" style={{ padding: "0.5rem" }}>
            <img
              src={p.url}
              alt={p.original_filename}
              style={{ width: "100%", height: 140, objectFit: "cover", borderRadius: 6 }}
            />
            <div style={{ fontSize: "0.78rem", margin: "0.35rem 0", overflow: "hidden", textOverflow: "ellipsis" }}>
              {p.original_filename} ({p.width}x{p.height})
            </div>
            <button className="btn btn-sm btn-danger" style={{ width: "100%" }} onClick={() => onDelete(p.id)}>
              Delete
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
