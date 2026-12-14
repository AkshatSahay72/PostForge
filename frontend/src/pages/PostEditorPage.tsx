import React, { useEffect, useState } from "react";
import { useLocation, useParams } from "react-router-dom";
import { api, LanguageCode, PostItem, PostVariantPreview, PostVersionItem, TemplateItem } from "../api";

export function PostEditorPage() {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navState = location.state as { initialPost?: PostItem } | null;
  const [post, setPost] = useState<PostItem | null>(navState?.initialPost ?? null);
  const [variants, setVariants] = useState<PostVariantPreview[]>(navState?.initialPost?.variants ?? []);
  const [versions, setVersions] = useState<PostVersionItem[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [instruction, setInstruction] = useState("");
  const [aspect, setAspect] = useState<"1:1" | "4:5">("1:1");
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

  const runAdjust = async (action: string, extra?: { template_id?: string; language?: LanguageCode }) => {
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

  const onDownload = async (format: "png" | "jpg") => {
    if (!post) return;
    setBusy(true);
    setError(null);
    try {
      const blob = await api.downloadPostBlob(post.id, aspect, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `postforge_${post.id}_${aspect.replace(":", "x")}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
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

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
        <h2 style={{ margin: 0 }}>Post Editor (v{post.current_version})</h2>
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

      <div className="grid-2">
        <div className="card">
          {variants.length > 0 && (
            <div className="variant-strip" aria-label="Template Variants">
              {variants.map((v) => {
                const activeTpl = String((post.config_json as { template_id?: string }).template_id || "");
                return (
                  <button
                    key={v.template_id}
                    type="button"
                    className={`variant-card ${activeTpl === v.template_id ? "active" : ""}`}
                    disabled={busy}
                    onClick={() => runAdjust("change_template", { template_id: v.template_id })}
                  >
                    <img src={v.preview_url} alt={v.template_name} />
                    <span>{v.template_name}</span>
                  </button>
                );
              })}
            </div>
          )}
          {post.preview_url && <img src={post.preview_url} alt="Post preview" className="preview-img" />}

          <div className="action-grid">
            <select
              className="select"
              style={{ gridColumn: "1 / -1" }}
              value={aspect}
              onChange={(e) => setAspect(e.target.value as "1:1" | "4:5")}
            >
              <option value="1:1">1:1 Square (1080x1080)</option>
              <option value="4:5">4:5 Portrait (1080x1350)</option>
            </select>
            <button className="btn btn-primary" disabled={busy} onClick={() => onDownload("png")}>
              Download PNG
            </button>
            <button className="btn" disabled={busy} onClick={() => onDownload("jpg")}>
              Download JPG
            </button>
            <button className="btn" disabled={busy} onClick={onShare}>
              Share
            </button>
            {post.status !== "approved" && (
              <button className="btn" disabled={busy} onClick={onApprove}>
                Approve Post
              </button>
            )}
          </div>
        </div>

        <div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Quick Adjust (Free, Instant)</h3>
            <div className="chip-row" style={{ marginBottom: "0.75rem" }}>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("bigger_text")}>
                A+ Bigger
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("smaller_text")}>
                A- Smaller
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("move_headline_top")}>
                Headline Top
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("move_headline_bottom")}>
                Headline Bottom
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("toggle_overlay")}>
                Toggle Overlay
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => runAdjust("cycle_color_scheme")}>
                Swap Colors
              </button>
            </div>
            <div className="grid-2">
              <div className="field" style={{ marginBottom: 0 }}>
                <label>Switch Template</label>
                <select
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
              <div className="field" style={{ marginBottom: 0 }}>
                <label>Language</label>
                <select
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
            </div>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Describe What to Fix ({post.revision_count}/5 AI edits)</h3>
            <form onSubmit={onRevise}>
              <div className="field">
                <input
                  className="input"
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                  placeholder="e.g. Make headline shorter and mention 10% off"
                  disabled={busy || post.revision_count >= 5}
                />
              </div>
              <button
                className="btn btn-primary"
                type="submit"
                disabled={busy || post.revision_count >= 5 || !instruction.trim()}
              >
                Apply AI Fix
              </button>
            </form>
          </div>

          {post.captions.length > 0 && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Caption Options</h3>
              {post.captions.map((cap, idx) => (
                <div key={idx} style={{ marginBottom: "0.6rem", fontSize: "0.9rem" }}>
                  <p style={{ margin: "0 0 0.25rem" }}>{cap}</p>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => navigator.clipboard.writeText(cap)}
                  >
                    Copy Caption {idx + 1}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Version History (Undo)</h3>
        {versions.map((v) => (
          <div
            key={v.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "0.5rem 0",
              borderBottom: "1px solid var(--border)",
            }}
          >
            <div>
              <strong>v{v.version_number}</strong> — <span style={{ color: "var(--muted)" }}>{v.instruction}</span>
            </div>
            {v.version_number !== post.current_version && (
              <button className="btn btn-sm" disabled={busy} onClick={() => onRestore(v.version_number)}>
                Restore v{v.version_number}
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
