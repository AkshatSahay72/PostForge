import React, { useDeferredValue, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, LanguageCode, MomentType, PhotoItem, PostIntent, StyleLevel, TemplateItem, TextAmount } from "../api";
import { runBrowserPhotoInsight } from "../services/browserInsight";
import { compressImageFile } from "../utils/imageCompress";

const MOMENT_CHIPS: Array<{ id: MomentType; label: string; sample: string }> = [
  { id: "fresh_stock", label: "Fresh Stock", sample: "Fresh stock just arrived at our counter today" },
  { id: "bought_today", label: "Bought Today", sample: "Picked up fresh supplies for our customers today" },
  { id: "behind_the_scenes", label: "Behind the Scenes", sample: "Preparing orders for our regular customers" },
  { id: "thank_you", label: "Thank You", sample: "Grateful to everyone who visited our shop today" },
  { id: "shop_update", label: "Shop Update", sample: "Open and ready to serve you today" },
  { id: "working_on", label: "Working On", sample: "Busy putting together today's orders" },
];

const WAITING_TIPS = [
  "Tip: Plain photos of real work get great engagement on WhatsApp Status.",
  "Tip: Posting 3 times a week keeps regular customers coming back.",
  "Tip: Natural daylight near your shop entrance makes products pop.",
  "Tip: You can switch between Plain, Simple, and Designed looks anytime.",
];

type GenStep = "uploaded" | "reading_photo" | "writing_words" | "designing" | "final_touches";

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
  const deferredDescription = useDeferredValue(description);
  const [intent, setIntent] = useState<PostIntent>(
    searchParams.get("intent") === "moment" ? "moment" : "promo"
  );
  const [momentType, setMomentType] = useState<MomentType>(
    (searchParams.get("moment_type") as MomentType) || "fresh_stock"
  );
  const [styleLevel, setStyleLevel] = useState<StyleLevel>(
    (searchParams.get("style_level") as StyleLevel) ||
      (searchParams.get("intent") === "moment" ? "plain" : "designed")
  );
  const [textAmount, setTextAmount] = useState<TextAmount>("normal");
  const [showDateStamp, setShowDateStamp] = useState(false);
  const [genStep, setGenStep] = useState<GenStep | null>(null);
  const [tipIdx, setTipIdx] = useState(0);
  const [slowNote, setSlowNote] = useState(false);
  const [listening, setListening] = useState(false);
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
        const [ph, tpl, shop] = await Promise.all([api.listPhotos(), api.listTemplates(), api.getShop().catch(() => null)]);
        setPhotos(ph);
        setTemplates(tpl);
        if (shop?.last_text_amount) setTextAmount(shop.last_text_amount);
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
    setGenStep("reading_photo");
    setUploadStage("Analyzing photo on your device...");
    setUploadError(null);
    setError(null);
    try {
      const compressed = await compressImageFile(rawFile, 2000, 0.85);
      const insight = await runBrowserPhotoInsight(compressed, "retail", (msg) => setUploadStage(msg));
      setUploadStage("Uploading photo...");
      const created = await api.uploadPhoto(compressed, {
        cutout: insight.cutoutBlob,
        clientProfile: insight.clientProfile,
      });
      setPhotos((prev) => [created, ...prev]);
      setSelectedPhotoId(created.id);
      setGenStep("uploaded");
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
      setGenStep(null);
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

  const onVoiceInput = () => {
    const SpeechRec = (window as unknown as Record<string, unknown>).SpeechRecognition ||
      (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    if (typeof SpeechRec !== "function") return;
    const rec = new (SpeechRec as new () => {
      lang: string;
      interimResults: boolean;
      onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
      onend: () => void;
      onerror: () => void;
      start: () => void;
    })();
    rec.lang = language === "hi" ? "hi-IN" : language === "pa" ? "pa-IN" : "en-IN";
    rec.interimResults = false;
    setListening(true);
    rec.onresult = (ev) => {
      const text = ev.results?.[0]?.[0]?.transcript || "";
      if (text) setDescription((prev) => (prev ? `${prev} ${text}` : text));
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    rec.start();
  };

  const hasSpeech =
    typeof window !== "undefined" &&
    Boolean(
      (window as unknown as Record<string, unknown>).SpeechRecognition ||
        (window as unknown as Record<string, unknown>).webkitSpeechRecognition
    );

  const onGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPhotoId) {
      setError("Please upload or select a product photo first.");
      return;
    }
    setBusy(true);
    setError(null);
    setSlowNote(false);
    setGenStep("writing_words");
    const tipTimer = window.setInterval(() => setTipIdx((i) => (i + 1) % WAITING_TIPS.length), 2800);
    const slowTimer = window.setTimeout(() => setSlowNote(true), 4500);
    const designTimer = window.setTimeout(() => setGenStep("designing"), 1400);
    try {
      const post = await api.createPost({
        photo_id: selectedPhotoId,
        description: description.trim() || MOMENT_CHIPS.find((c) => c.id === momentType)?.sample || "Fresh update from our shop",
        template_id: intent === "promo" ? selectedTemplate || undefined : undefined,
        language,
        intent,
        moment_type: intent === "moment" ? momentType : undefined,
        style_level: styleLevel,
        show_date_stamp: showDateStamp,
        text_amount: textAmount,
      });
      setGenStep("final_touches");
      navigate(`/posts/${post.id}`, { state: { initialPost: post } });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      window.clearInterval(tipTimer);
      window.clearTimeout(slowTimer);
      window.clearTimeout(designTimer);
      setBusy(false);
      setGenStep(null);
      setSlowNote(false);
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
          <div style={{ display: "flex", gap: "0.5rem", marginBottom: "0.85rem" }}>
            <button
              type="button"
              className={`btn btn-sm ${intent === "moment" ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => {
                setIntent("moment");
                setStyleLevel("plain");
              }}
            >
              Daily Moment
            </button>
            <button
              type="button"
              className={`btn btn-sm ${intent === "promo" ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => {
                setIntent("promo");
                setStyleLevel("designed");
              }}
            >
              Promo Post
            </button>
          </div>

          {intent === "moment" && (
            <div className="field">
              <label>Quick Moment Type</label>
              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                {MOMENT_CHIPS.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`btn btn-sm ${momentType === c.id ? "btn-primary" : ""}`}
                    onClick={() => {
                      setMomentType(c.id);
                      if (!description.trim()) setDescription(c.sample);
                    }}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="field">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
              <label>2. What do you want to say?</label>
              {hasSpeech && (
                <button type="button" className="btn btn-sm" onClick={onVoiceInput} disabled={listening}>
                  {listening ? "Listening..." : "Speak"}
                </button>
              )}
            </div>
            <textarea
              className="textarea"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={
                intent === "moment"
                  ? "Optional: e.g. Just unpacked fresh items at our counter today."
                  : "e.g. Fresh stock arrived today! Visit our store or call to order."
              }
              required={intent === "promo"}
            />
          </div>

          <div className="field">
            <label>Style Level</label>
            <div style={{ display: "flex", gap: "0.4rem" }}>
              {(["plain", "simple", "designed"] as StyleLevel[]).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  className={`btn btn-sm ${styleLevel === lvl ? "btn-primary" : ""}`}
                  style={{ flex: 1, textTransform: "capitalize" }}
                  onClick={() => setStyleLevel(lvl)}
                >
                  {lvl}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label>Text Amount</label>
            <div style={{ display: "flex", gap: "0.4rem" }}>
              {(["minimal", "normal", "story"] as TextAmount[]).map((amt) => (
                <button
                  key={amt}
                  type="button"
                  className={`btn btn-sm ${textAmount === amt ? "btn-primary" : ""}`}
                  style={{ flex: 1, textTransform: "capitalize" }}
                  onClick={() => setTextAmount(amt)}
                >
                  {amt}
                </button>
              ))}
            </div>
          </div>

          {styleLevel !== "designed" && (
            <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", fontSize: "0.9rem" }}>
              <input
                type="checkbox"
                checked={showDateStamp}
                onChange={(e) => setShowDateStamp(e.target.checked)}
              />
              Add today&apos;s date stamp
            </label>
          )}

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
            {intent === "promo" && (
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
            )}
          </div>

          {busy && (localPreviewUrl || selectedPhoto?.url) && (
            <div
              className="card"
              style={{
                padding: 0,
                overflow: "hidden",
                position: "relative",
                marginBottom: "0.85rem",
                background: "#0f172a",
              }}
            >
              <img
                src={localPreviewUrl || selectedPhoto?.url}
                alt="Draft preview"
                style={{ width: "100%", maxHeight: 260, objectFit: "cover", opacity: 0.72, display: "block" }}
              />
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  background: "linear-gradient(to top, rgba(15,23,42,0.88), transparent 60%)",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "flex-end",
                  padding: "0.9rem",
                  color: "#fff",
                }}
              >
                <div style={{ fontWeight: 700, fontSize: "1.05rem" }}>
                  {deferredDescription || "Creating your post..."}
                </div>
                <div style={{ fontSize: "0.82rem", opacity: 0.9, marginTop: "0.25rem" }}>
                  Step: {genStep === "writing_words" ? "Writing words..." : genStep === "designing" ? "Designing layout..." : "Final touches..."}
                  {slowNote ? " (Server warming up, hang tight!)" : ""}
                </div>
                <div style={{ fontSize: "0.78rem", opacity: 0.8, marginTop: "0.2rem" }}>
                  {WAITING_TIPS[tipIdx]}
                </div>
              </div>
            </div>
          )}

          <button className="btn btn-primary" type="submit" disabled={busy || uploading} style={{ width: "100%" }}>
            {busy
              ? "Creating your post..."
              : intent === "moment"
              ? "Share Today's Moment"
              : "Generate Branded Post"}
          </button>
        </div>
      </form>
    </div>
  );
}
