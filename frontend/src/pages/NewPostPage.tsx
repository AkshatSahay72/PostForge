import React, { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, LanguageCode, PhotoItem, TemplateItem } from "../api";
import { runBrowserPhotoInsight } from "../services/browserInsight";
import { compressImageFile } from "../utils/imageCompress";

export function NewPostPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [selectedPhotoId, setSelectedPhotoId] = useState("");
  const [localPreviewUrl, setLocalPreviewUrl] = useState<string | null>(null);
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
        // Empty initial uploader: do not auto-select previous photo
        if (!searchParams.get("template") && tpl[0]) setSelectedTemplate(tpl[0].slug);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load photos/templates");
      }
    })();
  }, []);

  useEffect(() => {
    return () => {
      if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    };
  }, [localPreviewUrl]);

  const onUploadPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const rawFile = e.target.files?.[0];
    e.target.value = "";
    if (!rawFile) return;
    if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    const instantUrl = URL.createObjectURL(rawFile);
    setLocalPreviewUrl(instantUrl);
    setUploading(true);
    setUploadStage("Preparing photo...");
    setUploadError(null);
    setError(null);
    try {
      const compressed = await compressImageFile(rawFile, 2000, 0.85);
      setUploadStage("Analyzing photo on your device...");
      const insight = await runBrowserPhotoInsight(compressed, "retail", (msg) => setUploadStage(msg));
      setUploadStage("Uploading photo...");
      const created = await api.uploadPhoto(compressed, {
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

  const onClearSelectedPhoto = () => {
    setSelectedPhotoId("");
    if (localPreviewUrl) {
      URL.revokeObjectURL(localPreviewUrl);
      setLocalPreviewUrl(null);
    }
    setUploadError(null);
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
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={onUploadPhoto}
              disabled={uploading}
              style={{ display: "none" }}
            />
            {!localPreviewUrl && !selectedPhoto ? (
              <button
                type="button"
                className="upload-btn"
                onClick={() => fileInputRef.current?.click()}
                disabled={uploading}
              >
                {uploading ? (uploadStage || "Uploading & optimizing photo...") : "+ Take or Choose Product Photo"}
              </button>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
                <div style={{ position: "relative", borderRadius: 12, overflow: "hidden", background: "var(--surface-2)", maxHeight: 260, display: "flex", justifyContent: "center" }}>
                  <img
                    src={localPreviewUrl || selectedPhoto?.url}
                    alt={selectedPhoto?.original_filename || "Selected photo"}
                    style={{ maxHeight: 260, width: "100%", objectFit: "contain" }}
                  />
                </div>
                {uploading && (
                  <div style={{ fontSize: "0.85rem", color: "var(--primary)", fontWeight: 600 }}>
                    {uploadStage || "Uploading..."}
                  </div>
                )}
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={uploading}
                    style={{ flex: 1 }}
                  >
                    Replace Photo
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-danger"
                    onClick={onClearSelectedPhoto}
                    disabled={uploading}
                    style={{ flex: 1 }}
                  >
                    Remove
                  </button>
                </div>
              </div>
            )}
            {uploadError && (
              <div className="error-box" style={{ marginTop: "0.6rem", marginBottom: 0 }}>
                {uploadError}
              </div>
            )}
          </div>

          {photos.length > 0 && (
            <div style={{ marginTop: "0.75rem" }}>
              <div style={{ fontSize: "0.82rem", color: "var(--text-muted)", marginBottom: "0.4rem", fontWeight: 600 }}>
                Recent photos (tap to reuse)
              </div>
              <div style={{ display: "flex", gap: "0.55rem", overflowX: "auto", paddingBottom: "0.35rem" }}>
                {photos.slice(0, 12).map((p) => (
                  <div
                    key={p.id}
                    className={`photo-thumb ${selectedPhotoId === p.id ? "selected" : ""}`}
                    style={{ position: "relative", flex: "0 0 84px", width: 84, height: 84 }}
                    onClick={() => {
                      if (localPreviewUrl) {
                        URL.revokeObjectURL(localPreviewUrl);
                        setLocalPreviewUrl(null);
                      }
                      setSelectedPhotoId(p.id);
                    }}
                  >
                    <img src={p.url} alt={p.original_filename} loading="lazy" decoding="async" width={84} height={84} />
                  </div>
                ))}
              </div>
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
