import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, LanguageCode, PhotoItem, TemplateItem } from "../api";
import { runBrowserPhotoInsight } from "../services/browserInsight";

export function NewPostPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [selectedPhotoId, setSelectedPhotoId] = useState("");
  const [selectedTemplate, setSelectedTemplate] = useState(searchParams.get("template") || "");
  const [language, setLanguage] = useState<LanguageCode>(
    (searchParams.get("lang") as LanguageCode) || "en"
  );
  const [description, setDescription] = useState(searchParams.get("prefill") || "");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadStage, setUploadStage] = useState<string>("");
  const [editingCategory, setEditingCategory] = useState(false);
  const [categoryInput, setCategoryInput] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const [ph, tpl] = await Promise.all([api.listPhotos(), api.listTemplates()]);
        setPhotos(ph);
        setTemplates(tpl);
        if (ph[0]) setSelectedPhotoId(ph[0].id);
        if (!searchParams.get("template") && tpl[0]) setSelectedTemplate(tpl[0].slug);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load photos/templates");
      }
    })();
  }, []);

  const onUploadPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadStage("Analyzing photo on your device...");
    setUploadError(null);
    setError(null);
    try {
      const insight = await runBrowserPhotoInsight(file, "retail", (msg) => setUploadStage(msg));
      setUploadStage("Uploading photo...");
      const created = await api.uploadPhoto(file, {
        cutout: insight.cutoutBlob,
        clientProfile: insight.clientProfile,
      });
      setPhotos((prev) => [created, ...prev]);
      setSelectedPhotoId(created.id);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      setUploadStage("");
    }
  };

  const selectedPhoto = photos.find((p) => p.id === selectedPhotoId) || null;

  const onSaveCategoryOverride = async () => {
    if (!selectedPhoto || !categoryInput.trim()) return;
    try {
      const updated = await api.overridePhotoInsight(selectedPhoto.id, categoryInput.trim());
      setPhotos((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setEditingCategory(false);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Could not update label");
    }
  };

  const onDeletePhoto = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    setUploadError(null);
    try {
      await api.deletePhoto(id, false);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not remove photo";
      if (msg.includes("existing post")) {
        if (!window.confirm("This photo is used in an existing post. Delete the photo and that post?")) {
          return;
        }
        await api.deletePhoto(id, true);
      } else {
        setUploadError(msg);
        return;
      }
    }
    setPhotos((prev) => {
      const next = prev.filter((p) => p.id !== id);
      if (selectedPhotoId === id) {
        setSelectedPhotoId(next[0]?.id || "");
      }
      return next;
    });
  };

  const onGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPhotoId) {
      setError("Please upload or select a product photo first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const post = await api.createPost({
        photo_id: selectedPhotoId,
        description,
        template_id: selectedTemplate || undefined,
        language,
      });
      navigate(`/posts/${post.id}`, { state: { initialPost: post } });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-container">
      <h2>Create New Post</h2>
      {error && <div className="error-box">{error}</div>}

      <form onSubmit={onGenerate}>
        <div className="card">
          <div className="field">
            <label>1. Upload or Pick a Real Product Photo</label>
            <label className="upload-btn">
              {uploading ? (uploadStage || "Uploading & optimizing photo...") : "+ Take or Choose Product Photo"}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={onUploadPhoto}
                disabled={uploading}
              />
            </label>
            {uploadError && (
              <div className="error-box" style={{ marginTop: "0.6rem", marginBottom: 0 }}>
                {uploadError}
              </div>
            )}
          </div>

          {photos.length > 0 && (
            <div className="photo-grid">
              {photos.map((p) => (
                <div
                  key={p.id}
                  className={`photo-thumb ${selectedPhotoId === p.id ? "selected" : ""}`}
                  style={{ position: "relative" }}
                  onClick={() => setSelectedPhotoId(p.id)}
                >
                  <img src={p.url} alt={p.original_filename} />
                  <button
                    type="button"
                    aria-label="Remove photo"
                    title="Remove photo"
                    onClick={(e) => onDeletePhoto(e, p.id)}
                    style={{
                      position: "absolute",
                      top: 6,
                      right: 6,
                      width: 48,
                      height: 48,
                      borderRadius: "999px",
                      border: "none",
                      background: "rgba(15, 23, 42, 0.78)",
                      color: "#ffffff",
                      fontWeight: 700,
                      fontSize: "0.9rem",
                      cursor: "pointer",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}

          {selectedPhoto?.photo_profile?.category_guess && (
            <div style={{ marginTop: "0.75rem", display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
              {!editingCategory ? (
                <>
                  <span className="badge" style={{ background: "var(--primary-soft)", color: "var(--primary)", padding: "0.35rem 0.7rem" }}>
                    We see: <strong>{selectedPhoto.photo_profile.category_guess}</strong>. Right?
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setCategoryInput(selectedPhoto.photo_profile?.category_guess || "");
                      setEditingCategory(true);
                    }}
                  >
                    Edit
                  </button>
                </>
              ) : (
                <>
                  <input
                    className="input"
                    style={{ width: "auto", flex: 1 }}
                    value={categoryInput}
                    onChange={(e) => setCategoryInput(e.target.value)}
                    placeholder="What is in this photo?"
                  />
                  <button type="button" className="btn btn-sm btn-primary" onClick={onSaveCategoryOverride}>
                    Save
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => setEditingCategory(false)}>
                    Cancel
                  </button>
                </>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <div className="field">
            <label>2. What do you want to say?</label>
            <textarea
              className="textarea"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="e.g. Fresh stock arrived today! 20% off this weekend — visit our store or call to order."
              required
            />
          </div>

          <div className="grid-2">
            <div className="field">
              <label htmlFor="new-post-lang">Language</label>
              <select
                id="new-post-lang"
                className="select"
                value={language}
                onChange={(e) => setLanguage(e.target.value as LanguageCode)}
              >
                <option value="en">English</option>
                <option value="hinglish">Hinglish</option>
                <option value="hi">Hindi (हिंदी)</option>
                <option value="pa">Punjabi (ਪੰਜਾਬੀ)</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="new-post-tpl">Template</label>
              <select
                id="new-post-tpl"
                className="select"
                value={selectedTemplate}
                onChange={(e) => setSelectedTemplate(e.target.value)}
              >
                {templates.map((t) => (
                  <option key={t.slug} value={t.slug}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <button className="btn btn-primary" type="submit" disabled={busy} style={{ width: "100%" }}>
            {busy ? "Generating post..." : "Generate Branded Post"}
          </button>
        </div>
      </form>
    </div>
  );
}
