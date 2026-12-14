import React, { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api, LanguageCode, PostItem, PostVariantPreview, PostVersionItem, RecipeConfig, TemplateItem } from "../api";
import { BottomSheet } from "../components/BottomSheet";

type SheetKind = "adjust" | "revise" | "captions" | "history" | "save_fallback" | null;

export function PostEditorPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const navState = location.state as { initialPost?: PostItem } | null;
  const [post, setPost] = useState<PostItem | null>(navState?.initialPost ?? null);
  const [variants, setVariants] = useState<PostVariantPreview[]>(navState?.initialPost?.variants ?? []);
  const [versions, setVersions] = useState<PostVersionItem[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [instruction, setInstruction] = useState("");
  const [aspect, setAspect] = useState<"1:1" | "4:5">("1:1");
  const [openSheet, setOpenSheet] = useState<SheetKind>(null);
  const [fallbackImageUrl, setFallbackImageUrl] = useState<string | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    if (!id) return;
    try {
      const [p, vers, tpls] = await Promise.all([
        api.getPost(id),
        api.listVersions(id),
        api.listTemplates(),
      ]);
      setPost(p);
      if (p.variants && p.variants.length > 0) {
        setVariants(p.variants);
      }
      setVersions(vers);
      setTemplates(tpls);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load post");
    }
  };

  useEffect(() => {
    void loadAll();
  }, [id]);

  useEffect(() => {
    return () => {
      if (fallbackImageUrl) URL.revokeObjectURL(fallbackImageUrl);
    };
  }, [fallbackImageUrl]);

  const runAdjust = async (
    action: string,
    extra?: { template_id?: string; language?: LanguageCode; recipe?: Partial<RecipeConfig> }
  ) => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.adjustPost(post.id, { action, ...extra });
      setPost(updated);
      setVersions(await api.listVersions(post.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Adjust failed");
    } finally {
      setBusy(false);
    }
  };

  const onRevise = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!post || !instruction.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.revisePost(post.id, instruction);
      setPost(updated);
      setInstruction("");
      setVersions(await api.listVersions(post.id));
      setOpenSheet(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Revision failed");
    } finally {
      setBusy(false);
    }
  };

  const onRestore = async (versionNum: number) => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.restoreVersion(post.id, versionNum);
      setPost(updated);
      setVersions(await api.listVersions(post.id));
      setOpenSheet(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Restore failed");
    } finally {
      setBusy(false);
    }
  };

  const onApprove = async () => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      setPost(await api.approvePost(post.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approve failed");
    } finally {
      setBusy(false);
    }
  };

  const onDownload = async (format: "png" | "jpg" = "png") => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      const blob = await api.downloadPostBlob(post.id, aspect, format);
      const url = URL.createObjectURL(blob);
      const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
      if (isIOS) {
        if (fallbackImageUrl) URL.revokeObjectURL(fallbackImageUrl);
        setFallbackImageUrl(url);
        setOpenSheet("save_fallback");
        return;
      }
      const a = document.createElement("a");
      a.href = url;
      a.download = `postforge_${post.id}_${aspect.replace(":", "x")}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed");
    } finally {
      setBusy(false);
    }
  };

  const onShare = async () => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      const blob = await api.downloadPostBlob(post.id, aspect, "png");
      const file = new File([blob], `postforge_${post.id}.png`, { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({
          files: [file],
          title: "PostForge Social Post",
          text: post.captions[0] || post.description,
        });
      } else {
        await onDownload("png");
      }
    } catch (e) {
      if (e instanceof Error && e.name !== "AbortError") {
        setError(e.message || "Share failed");
      }
    } finally {
      setBusy(false);
    }
  };

  if (!post) {
    return (
      <div className="page-container">
        {error ? <div className="error-box">{error}</div> : <p>Loading post...</p>}
      </div>
    );
  }

  const curRecipe = (post.config_json as { recipe?: RecipeConfig }).recipe;

  return (
    <div className="page-container">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.5rem",
          flexWrap: "wrap",
          marginBottom: "0.75rem",
        }}
      >
        <button type="button" className="btn btn-sm" onClick={() => navigate("/")}>
          ← Back
        </button>
        <h2 style={{ margin: 0, fontSize: "1.1rem" }}>Post (v{post.current_version})</h2>
        <span className={`badge ${post.status === "approved" ? "badge-approved" : ""}`}>{post.status}</span>
      </div>

      {error && <div className="error-box">{error}</div>}

      {post.warnings.length > 0 && (
        <div className="warning-box">
          <strong>Renderer Warnings:</strong>
          <ul style={{ margin: "0.35rem 0 0", paddingLeft: "1.2rem" }}>
            {post.warnings.map((w, idx) => (
              <li key={idx}>
                [{w.code}] {w.zone ? `(${w.zone}) ` : ""}
                {w.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="card">
        {post.preview_url && (
          <div className="preview-frame" style={{ marginBottom: "0.75rem" }}>
            <img src={post.preview_url} alt="Post preview" className="preview-img" />
          </div>
        )}

        {variants.length > 0 && (
          <div className="variant-strip" aria-label="Design Variants">
            {variants.map((v, idx) => {
              const activeTpl = String((post.config_json as { template_id?: string }).template_id || "");
              const isActive =
                v.recipe && curRecipe
                  ? curRecipe.layout_family === v.recipe.layout_family &&
                    curRecipe.palette_strategy === v.recipe.palette_strategy
                  : activeTpl === v.template_id;
              return (
                <button
                  key={`${v.template_id}-${idx}`}
                  type="button"
                  className={`variant-card ${isActive ? "active" : ""}`}
                  disabled={busy}
                  onClick={() =>
                    v.recipe
                      ? runAdjust("set_recipe", { recipe: v.recipe })
                      : runAdjust("change_template", { template_id: v.template_id })
                  }
                >
                  <img src={v.preview_url} alt={v.template_name} />
                  <span>{v.template_name}</span>
                </button>
              );
            })}
          </div>
        )}

        <div className="field" style={{ marginBottom: "0.5rem" }}>
          <label htmlFor="export-aspect-select">Post Size</label>
          <select
            id="export-aspect-select"
            className="select"
            value={aspect}
            onChange={(e) => setAspect(e.target.value as "1:1" | "4:5")}
          >
            <option value="1:1">1:1 Square (1080x1080)</option>
            <option value="4:5">4:5 Portrait (1080x1350)</option>
          </select>
        </div>

        <div className="secondary-actions-row">
          <button type="button" className="btn" disabled={busy} onClick={() => runAdjust("different_look")}>
            Different Look
          </button>
          <button type="button" className="btn" onClick={() => setOpenSheet("adjust")}>
            Adjust Design
          </button>
          <button type="button" className="btn" onClick={() => setOpenSheet("revise")}>
            Describe Fix ({post.revision_count}/5)
          </button>
          <button type="button" className="btn" onClick={() => setOpenSheet("captions")}>
            Captions ({post.captions.length})
          </button>
          <button type="button" className="btn" onClick={() => setOpenSheet("history")}>
            History ({versions.length})
          </button>
          {post.status !== "approved" && (
            <button type="button" className="btn" disabled={busy} onClick={onApprove}>
              Approve Post
            </button>
          )}
        </div>
      </div>

      {/* Single fixed bottom action bar */}
      <div className="sticky-bottom-bar" role="region" aria-label="Download and Share">
        <button type="button" className="btn" disabled={busy} onClick={() => onDownload("png")}>
          Download
        </button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={onShare}>
          Share
        </button>
      </div>

      {/* Bottom Sheet: Adjust Design */}
      <BottomSheet open={openSheet === "adjust"} title="Adjust Design" onClose={() => setOpenSheet(null)}>
        <div className="chip-row" style={{ marginBottom: "0.85rem" }}>
          <button className="btn" disabled={busy} onClick={() => runAdjust("bigger_text")}>
            A+ Bigger
          </button>
          <button className="btn" disabled={busy} onClick={() => runAdjust("smaller_text")}>
            A- Smaller
          </button>
          <button
            className="btn"
            disabled={busy}
            onClick={() =>
              runAdjust("set_recipe", {
                recipe: { decorations_enabled: !(curRecipe?.decorations_enabled ?? true) },
              })
            }
          >
            Decorations: {(curRecipe?.decorations_enabled ?? true) ? "On" : "Off"}
          </button>
          <button className="btn" disabled={busy} onClick={() => runAdjust("cycle_color_scheme")}>
            Swap Colors
          </button>
        </div>

        <div className="grid-2">
          <div className="field">
            <label htmlFor="adjust-layout">Layout</label>
            <select
              id="adjust-layout"
              className="select"
              value={curRecipe?.layout_family || "centered_hero"}
              onChange={(e) => runAdjust("set_recipe", { recipe: { layout_family: e.target.value } })}
              disabled={busy}
            >
              <option value="centered_hero">Centered Hero</option>
              <option value="full_bleed_bottom">Full-Bleed Bottom</option>
              <option value="split_left">Split Left</option>
              <option value="split_right">Split Right</option>
              <option value="diagonal_split">Diagonal Split</option>
              <option value="polaroid_card">Polaroid Card</option>
              <option value="big_type_poster">Big-Type Poster</option>
              <option value="minimal_editorial">Minimal Editorial</option>
              <option value="badge_sticker">Badge Sticker</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="adjust-palette">Palette</label>
            <select
              id="adjust-palette"
              className="select"
              value={curRecipe?.palette_strategy || "complementary"}
              onChange={(e) => runAdjust("set_recipe", { recipe: { palette_strategy: e.target.value } })}
              disabled={busy}
            >
              <option value="complementary">Photo Complementary</option>
              <option value="analogous">Photo Analogous</option>
              <option value="triadic">Photo Triadic</option>
              <option value="monochrome">Photo Monochrome</option>
              <option value="photo_only">Photo Only</option>
              <option value="logo_mix">Logo + Photo Mix</option>
              <option value="logo_only">Logo Colors Only</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="adjust-font">Font Mood</label>
            <select
              id="adjust-font"
              className="select"
              value={curRecipe?.type_pairing || "bold_display"}
              onChange={(e) => runAdjust("set_recipe", { recipe: { type_pairing: e.target.value } })}
              disabled={busy}
            >
              <option value="bold_display">Bold Display</option>
              <option value="elegant_editorial">Elegant Editorial</option>
              <option value="condensed_poster">Condensed Poster</option>
              <option value="rounded_friendly">Rounded Friendly</option>
              <option value="handwritten_accent">Traditional / Accent</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="adjust-align">Alignment</label>
            <select
              id="adjust-align"
              className="select"
              value={curRecipe?.alignment || "center"}
              onChange={(e) =>
                runAdjust("set_recipe", {
                  recipe: { alignment: e.target.value as "left" | "center" | "right" },
                })
              }
              disabled={busy}
            >
              <option value="left">Left</option>
              <option value="center">Center</option>
              <option value="right">Right</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="adjust-lang">Language</label>
            <select
              id="adjust-lang"
              className="select"
              value={String((post.config_json as { language?: string }).language || "en")}
              onChange={(e) => runAdjust("change_language", { language: e.target.value as LanguageCode })}
              disabled={busy}
            >
              <option value="en">English</option>
              <option value="hinglish">Hinglish</option>
              <option value="hi">Hindi</option>
              <option value="pa">Punjabi</option>
            </select>
          </div>
          {templates.length > 0 && (
            <div className="field">
              <label htmlFor="adjust-template">Base Template</label>
              <select
                id="adjust-template"
                className="select"
                value={String((post.config_json as { template_id?: string }).template_id || "")}
                onChange={(e) => runAdjust("change_template", { template_id: e.target.value })}
                disabled={busy}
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
      </BottomSheet>

      {/* Bottom Sheet: Describe What to Fix */}
      <BottomSheet
        open={openSheet === "revise"}
        title={`Describe Fix (${post.revision_count}/5)`}
        onClose={() => setOpenSheet(null)}
      >
        <form onSubmit={onRevise}>
          <div className="field">
            <label htmlFor="revise-input">What should we change?</label>
            <input
              id="revise-input"
              className="input"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="e.g. Make headline shorter and warmer"
              disabled={busy || post.revision_count >= 5}
            />
          </div>
          <button
            className="btn btn-primary"
            style={{ width: "100%" }}
            type="submit"
            disabled={busy || post.revision_count >= 5 || !instruction.trim()}
          >
            Apply AI Fix
          </button>
        </form>
      </BottomSheet>

      {/* Bottom Sheet: Captions */}
      <BottomSheet open={openSheet === "captions"} title="Caption Options" onClose={() => setOpenSheet(null)}>
        {post.captions.length === 0 ? (
          <p style={{ color: "var(--text-muted)" }}>No captions generated yet.</p>
        ) : (
          post.captions.map((cap, idx) => (
            <div key={idx} className="card">
              <p style={{ margin: "0 0 0.5rem" }}>{cap}</p>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  void navigator.clipboard?.writeText(cap);
                  setCopiedIdx(idx);
                  setTimeout(() => setCopiedIdx(null), 2000);
                }}
              >
                {copiedIdx === idx ? "Copied!" : `Copy Caption ${idx + 1}`}
              </button>
            </div>
          ))
        )}
      </BottomSheet>

      {/* Bottom Sheet: Version History */}
      <BottomSheet open={openSheet === "history"} title="Version History" onClose={() => setOpenSheet(null)}>
        {versions.map((v) => (
          <div
            key={v.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.5rem",
              flexWrap: "wrap",
              padding: "0.6rem 0",
              borderBottom: "1px solid var(--border)",
            }}
          >
            <div style={{ minWidth: 0 }}>
              <strong>v{v.version_number}</strong> —{" "}
              <span style={{ color: "var(--text-muted)" }}>{v.instruction}</span>
            </div>
            {v.version_number !== post.current_version && (
              <button className="btn" disabled={busy} onClick={() => onRestore(v.version_number)}>
                Restore v{v.version_number}
              </button>
            )}
          </div>
        ))}
      </BottomSheet>

      {/* Bottom Sheet: iOS Long-Press Save Fallback */}
      <BottomSheet
        open={openSheet === "save_fallback"}
        title="Save Image"
        onClose={() => setOpenSheet(null)}
      >
        <p style={{ marginTop: 0 }}>Long-press the image below and tap &ldquo;Save to Photos&rdquo;, or tap Download JPG:</p>
        {fallbackImageUrl && (
          <div className="preview-frame" style={{ marginBottom: "0.75rem" }}>
            <img src={fallbackImageUrl} alt="Exported post" className="preview-img" />
          </div>
        )}
        {fallbackImageUrl && (
          <a className="btn btn-primary" style={{ width: "100%" }} href={fallbackImageUrl} download={`postforge_${post.id}.png`}>
            Download PNG Link
          </a>
        )}
      </BottomSheet>
    </div>
  );
}
