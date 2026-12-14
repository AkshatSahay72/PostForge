import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import * as Tabs from "@radix-ui/react-tabs";
import { Check, Download, History, MessageSquare, MoreVertical, Palette, Share2, Sparkles, Sliders, Undo2 } from "lucide-react";
import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api, LanguageCode, PostItem, PostVariantPreview, PostVersionItem, RecipeConfig, TemplateItem } from "../api";
import { BottomSheet } from "../components/BottomSheet";

type SheetKind = "look" | "design" | "fix" | "captions" | "history" | "save_fallback" | null;

const FIX_SUGGESTIONS = [
  "Bigger headline",
  "Change colors",
  "Shorter text",
  "More festive",
  "Different photo crop",
];

function isValidFixInstruction(txt: string): boolean {
  const trimmed = txt.trim();
  if (trimmed.length < 8 || trimmed.length > 200) return false;
  // Must contain at least two real 2+ letter words and not be repeated single chars like "aaaaaaaa"
  const words = trimmed.match(/[\p{L}]{2,}/gu) || [];
  if (words.length < 2) return false;
  if (/(.)\1{4,}/u.test(trimmed)) return false;
  return true;
}

const VariantCard = memo(function VariantCard({
  variant,
  isSelected,
  isApplied,
  disabled,
  onSelect,
}: {
  variant: PostVariantPreview;
  isSelected: boolean;
  isApplied: boolean;
  disabled: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      className={`variant-card ${isSelected || isApplied ? "active" : ""}`}
      disabled={disabled}
      onClick={onSelect}
    >
      <img
        src={variant.thumb_url || variant.preview_url}
        alt={variant.template_name}
        width={160}
        height={160}
        loading="lazy"
      />
      <span>
        {variant.template_name}
        {isApplied ? " ✓" : ""}
      </span>
    </button>
  );
});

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
  const [desktopTab, setDesktopTab] = useState<"look" | "design" | "fix" | "captions" | "history">("look");
  const [stagedVariant, setStagedVariant] = useState<PostVariantPreview | null>(null);
  const [compareBefore, setCompareBefore] = useState(false);
  const [optimisticRecipe, setOptimisticRecipe] = useState<Partial<RecipeConfig> | null>(null);
  const [lastUndoVersion, setLastUndoVersion] = useState<number | null>(null);
  const [fallbackImageUrl, setFallbackImageUrl] = useState<string | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [updatingPreview, setUpdatingPreview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suggestedFacts, setSuggestedFacts] = useState(navState?.initialPost?.suggested_facts ?? []);
  const [slotDraft, setSlotDraft] = useState<{ hook: string; story_line: string; closing: string }>({
    hook: String(navState?.initialPost?.config_json?.hook || navState?.initialPost?.config_json?.headline || ""),
    story_line: String(navState?.initialPost?.config_json?.story_line || navState?.initialPost?.config_json?.subline || ""),
    closing: String(navState?.initialPost?.config_json?.closing || navState?.initialPost?.config_json?.cta || ""),
  });
  const initialSlotsRef = useRef(slotDraft);

  const abortRef = useRef<AbortController | null>(null);
  const debounceRef = useRef<number | null>(null);

  const loadAll = useCallback(async () => {
    if (!id) return;
    try {
      const [p, vers, tpls] = await Promise.all([
        api.getPost(id),
        api.listVersions(id),
        api.listTemplates(),
      ]);
      setPost(p);
      onSyncSlotsFromPost(p);
      if (p.variants && p.variants.length > 0) setVariants(p.variants);
      setVersions(vers);
      setTemplates(tpls);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load post");
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    return () => {
      if (fallbackImageUrl) URL.revokeObjectURL(fallbackImageUrl);
      abortRef.current?.abort();
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, [fallbackImageUrl]);

  const executeAdjust = useCallback(
    async (
      action: string,
      extra?: { template_id?: string; language?: LanguageCode; recipe?: Partial<RecipeConfig> }
    ) => {
      if (!post) return;
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setUpdatingPreview(true);
      setError(null);
      try {
        const updated = await api.adjustPost(post.id, { action, ...extra }, ctrl.signal);
        setPost(updated);
        setOptimisticRecipe(null);
        setStagedVariant(null);
        setVersions(await api.listVersions(post.id));
      } catch (e) {
        if (e instanceof Error && e.name === "AbortError") return;
        setOptimisticRecipe(null);
        setError(e instanceof Error ? e.message : "Adjust failed");
      } finally {
        setUpdatingPreview(false);
      }
    },
    [post]
  );

  const scheduleAdjust = useCallback(
    (
      action: string,
      extra?: { template_id?: string; language?: LanguageCode; recipe?: Partial<RecipeConfig> },
      immediate = false
    ) => {
      if (extra?.recipe) {
        setOptimisticRecipe((prev) => ({ ...(prev || {}), ...extra.recipe }));
      }
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
      if (immediate) {
        void executeAdjust(action, extra);
      } else {
        debounceRef.current = window.setTimeout(() => {
          void executeAdjust(action, extra);
        }, 220);
      }
    },
    [executeAdjust]
  );

  const onRevise = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!post || !isValidFixInstruction(instruction)) return;
    const prevVer = post.current_version;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.revisePost(post.id, instruction.trim());
      setPost(updated);
      setLastUndoVersion(prevVer);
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
      setLastUndoVersion(null);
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

  const baseRecipe = (post?.config_json as { recipe?: RecipeConfig } | undefined)?.recipe;
  const curRecipe = useMemo(
    () => (baseRecipe || optimisticRecipe ? { ...(baseRecipe || {}), ...(optimisticRecipe || {}) } : undefined),
    [baseRecipe, optimisticRecipe]
  );

  if (!post) {
    return (
      <div className="page-container">
        {error ? <div className="error-box">{error}</div> : <div className="card skeleton-card" style={{ height: 380 }} />}
      </div>
    );
  }

  const v1Url = versions.find((v) => v.version_number === 1)?.preview_url;
  const activePreviewUrl = compareBefore && v1Url ? v1Url : stagedVariant?.preview_url || post.preview_url;
  const fixesLeft = Math.max(0, 5 - post.revision_count);
  const fixValid = isValidFixInstruction(instruction);

  const renderLooksPanel = () => (
    <div>
      {variants.length > 0 && (
        <div className="variant-strip" aria-label="Design Variants">
          {variants.map((v, idx) => {
            const isApplied =
              Boolean(v.recipe && baseRecipe && baseRecipe.layout_family === v.recipe.layout_family && baseRecipe.palette_strategy === v.recipe.palette_strategy) ||
              (!v.recipe && String((post.config_json as { template_id?: string }).template_id || "") === v.template_id);
            const isSelected = stagedVariant === v;
            return (
              <VariantCard
                key={`${v.template_id}-${idx}`}
                variant={v}
                isSelected={isSelected}
                isApplied={isApplied}
                disabled={busy}
                onSelect={() => setStagedVariant(v)}
              />
            );
          })}
        </div>
      )}
      {stagedVariant && (
        <div style={{ display: "flex", gap: "0.5rem", marginBottom: "0.75rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-primary"
            style={{ flex: 1 }}
            disabled={updatingPreview}
            onClick={() =>
              stagedVariant.recipe
                ? scheduleAdjust("set_recipe", { recipe: stagedVariant.recipe }, true)
                : scheduleAdjust("change_template", { template_id: stagedVariant.template_id }, true)
            }
          >
            <Check size={16} aria-hidden="true" />
            <span>Use this look</span>
          </button>
          <button type="button" className="btn" onClick={() => setStagedVariant(null)}>
            Cancel
          </button>
        </div>
      )}
      <button
        type="button"
        className="btn"
        style={{ width: "100%" }}
        disabled={updatingPreview}
        onClick={() => scheduleAdjust("different_look", undefined, true)}
      >
        <Sparkles size={16} aria-hidden="true" />
        <span>Try a Different Look</span>
      </button>
    </div>
  );

  const curStyleLevel = ((post?.config_json?.style_level as string) || "designed") as "plain" | "simple" | "designed";
  const curTextAmount = ((post?.config_json?.text_amount as string) || "normal") as "minimal" | "normal" | "story";

  const onSyncSlotsFromPost = (p: PostItem) => {
    const next = {
      hook: String(p.config_json?.hook || p.config_json?.headline || ""),
      story_line: String(p.config_json?.story_line || p.config_json?.subline || ""),
      closing: String(p.config_json?.closing || p.config_json?.cta || ""),
    };
    setSlotDraft(next);
    if (!initialSlotsRef.current.hook && next.hook) {
      initialSlotsRef.current = next;
    }
  };

  const onApplySlotEdit = (field?: "hook" | "story_line" | "closing") => {
    const payload = field
      ? { [field]: slotDraft[field] }
      : { hook: slotDraft.hook, story_line: slotDraft.story_line, closing: slotDraft.closing };
    scheduleAdjust("set_slots", { slots: payload } as unknown as Record<string, unknown>, true);
  };

  const onResetSlot = (field: "hook" | "story_line" | "closing") => {
    const orig = initialSlotsRef.current[field];
    setSlotDraft((prev) => ({ ...prev, [field]: orig }));
    scheduleAdjust("set_slots", { slots: { [field]: orig } } as unknown as Record<string, unknown>, true);
  };

  const renderDesignPanel = () => (
    <div>
      <div className="field" style={{ marginBottom: "0.85rem" }}>
        <label>Style Level</label>
        <div style={{ display: "flex", gap: "0.4rem" }}>
          {(["plain", "simple", "designed"] as const).map((lvl) => (
            <button
              key={lvl}
              type="button"
              className={`btn btn-sm ${curStyleLevel === lvl ? "btn-primary" : ""}`}
              style={{ flex: 1, textTransform: "capitalize" }}
              onClick={() => scheduleAdjust("set_style_level", { style_level: lvl } as unknown as Record<string, unknown>, true)}
            >
              {lvl}
            </button>
          ))}
        </div>
      </div>

      <div className="field" style={{ marginBottom: "0.85rem" }}>
        <label>Text Amount</label>
        <div style={{ display: "flex", gap: "0.4rem" }}>
          {(["minimal", "normal", "story"] as const).map((amt) => (
            <button
              key={amt}
              type="button"
              className={`btn btn-sm ${curTextAmount === amt ? "btn-primary" : ""}`}
              style={{ flex: 1, textTransform: "capitalize" }}
              onClick={() => scheduleAdjust("set_text_amount", { text_amount: amt } as unknown as Record<string, unknown>, true)}
            >
              {amt}
            </button>
          ))}
        </div>
      </div>

      <div className="card" style={{ marginBottom: "0.85rem", padding: "0.75rem" }}>
        <div style={{ fontWeight: 700, fontSize: "0.88rem", marginBottom: "0.5rem" }}>
          Edit Text Slots (Free, instant)
        </div>
        {(["hook", "story_line", "closing"] as const).map((slotKey) => (
          <div key={slotKey} className="field" style={{ marginBottom: "0.55rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <label htmlFor={`slot-${slotKey}`} style={{ fontSize: "0.8rem", textTransform: "capitalize" }}>
                {slotKey.replace("_", " ")}
              </label>
              <button type="button" className="btn btn-sm" style={{ minHeight: 32, padding: "0.15rem 0.5rem", fontSize: "0.75rem" }} onClick={() => onResetSlot(slotKey)}>
                Reset to suggestion
              </button>
            </div>
            <div style={{ display: "flex", gap: "0.4rem" }}>
              <input
                id={`slot-${slotKey}`}
                className="input"
                value={slotDraft[slotKey]}
                onChange={(e) => setSlotDraft((prev) => ({ ...prev, [slotKey]: e.target.value }))}
              />
              <button type="button" className="btn btn-sm btn-primary" onClick={() => onApplySlotEdit(slotKey)}>
                Apply
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="chip-row" style={{ marginBottom: "0.85rem" }}>
        <button type="button" className="btn" onClick={() => scheduleAdjust("bigger_text")}>
          A+ Bigger
        </button>
        <button type="button" className="btn" onClick={() => scheduleAdjust("smaller_text")}>
          A- Smaller
        </button>
        <button
          type="button"
          className="btn"
          onClick={() =>
            scheduleAdjust("set_recipe", {
              recipe: { decorations_enabled: !(curRecipe?.decorations_enabled ?? true) },
            })
          }
        >
          Decorations: {(curRecipe?.decorations_enabled ?? true) ? "On" : "Off"}
        </button>
        <button type="button" className="btn" onClick={() => scheduleAdjust("cycle_color_scheme")}>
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
            onChange={(e) => scheduleAdjust("set_recipe", { recipe: { layout_family: e.target.value } })}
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
            onChange={(e) => scheduleAdjust("set_recipe", { recipe: { palette_strategy: e.target.value } })}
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
            onChange={(e) => scheduleAdjust("set_recipe", { recipe: { type_pairing: e.target.value } })}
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
              scheduleAdjust("set_recipe", {
                recipe: { alignment: e.target.value as "left" | "center" | "right" },
              })
            }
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
            onChange={(e) => scheduleAdjust("change_language", { language: e.target.value as LanguageCode }, true)}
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
              onChange={(e) => scheduleAdjust("change_template", { template_id: e.target.value }, true)}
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
    </div>
  );

  const renderFixPanel = () => (
    <form onSubmit={onRevise}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
        <span className="badge">{fixesLeft} of 5 fixes left</span>
        <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>{instruction.trim().length}/200</span>
      </div>
      <div className="suggestion-chips">
        {FIX_SUGGESTIONS.map((chip) => (
          <button
            key={chip}
            type="button"
            className="btn btn-sm suggestion-chip"
            onClick={() => setInstruction(chip)}
          >
            {chip}
          </button>
        ))}
      </div>
      <div className="field">
        <label htmlFor="revise-input">Describe what to change (min 8 chars)</label>
        <textarea
          id="revise-input"
          className="textarea"
          maxLength={200}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="e.g. Make headline shorter and warmer, keep photo centered"
          disabled={busy || fixesLeft <= 0}
        />
        <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginTop: "0.3rem" }}>
          Example: &ldquo;Use festive tone in Hindi&rdquo; or &ldquo;Make subline shorter&rdquo;
        </div>
      </div>
      <button
        className="btn btn-primary"
        style={{ width: "100%" }}
        type="submit"
        disabled={busy || fixesLeft <= 0 || !fixValid}
      >
        {busy ? "Applying fix..." : "Apply AI Fix"}
      </button>
    </form>
  );

  const renderCaptionsPanel = () => (
    <div>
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
    </div>
  );

  const renderHistoryPanel = () => (
    <div>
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
            <button type="button" className="btn" disabled={busy} onClick={() => onRestore(v.version_number)}>
              Restore v{v.version_number}
            </button>
          )}
        </div>
      ))}
    </div>
  );

  return (
    <div className="editor-shell">
      <div className="editor-header-bar">
        <button type="button" className="btn btn-sm" onClick={() => navigate("/")}>
          ← Back
        </button>
        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
          <h1 style={{ margin: 0, fontSize: "1.05rem" }}>Post (v{post.current_version})</h1>
          <span className={`badge ${post.status === "approved" ? "badge-approved" : ""}`}>{post.status}</span>
        </div>
        <DropdownMenu.Root>
          <DropdownMenu.Trigger asChild>
            <button type="button" className="btn btn-icon" aria-label="Post actions">
              <MoreVertical size={20} aria-hidden="true" />
            </button>
          </DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content className="menu-content" align="end" sideOffset={6}>
              {post.status !== "approved" && (
                <DropdownMenu.Item className="menu-item" onSelect={() => void onApprove()}>
                  <Check size={16} aria-hidden="true" />
                  <span>Approve Post</span>
                </DropdownMenu.Item>
              )}
              <DropdownMenu.Item className="menu-item" onSelect={() => void onDownload("jpg")}>
                <Download size={16} aria-hidden="true" />
                <span>Download JPG</span>
              </DropdownMenu.Item>
              {v1Url && post.current_version > 1 && (
                <DropdownMenu.Item className="menu-item" onSelect={() => setCompareBefore((c) => !c)}>
                  <span>{compareBefore ? "Show Current" : "Compare v1"}</span>
                </DropdownMenu.Item>
              )}
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>
      </div>

      {error && <div className="error-box">{error}</div>}
      {suggestedFacts.length > 0 && (
        <div className="card" style={{ borderColor: "var(--primary)", background: "var(--primary-soft)", marginBottom: "0.75rem" }}>
          <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>Save this about your shop?</div>
          {suggestedFacts.map((fact) => (
            <div key={fact.id} style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap", padding: "0.3rem 0" }}>
              <span style={{ flex: 1, minWidth: 180, fontSize: "0.9rem" }}>{fact.text}</span>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={async () => {
                  await api.updateFact(fact.id, { status: "confirmed" });
                  setSuggestedFacts((prev) => prev.filter((f) => f.id !== fact.id));
                }}
              >
                Save
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={async () => {
                  await api.updateFact(fact.id, { status: "rejected" });
                  setSuggestedFacts((prev) => prev.filter((f) => f.id !== fact.id));
                }}
              >
                Dismiss
              </button>
            </div>
          ))}
        </div>
      )}
      {lastUndoVersion !== null && (
        <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
          <span>AI fix applied.</span>
          <button type="button" className="btn btn-sm" onClick={() => void onRestore(lastUndoVersion)}>
            <Undo2 size={16} aria-hidden="true" />
            <span>Undo</span>
          </button>
        </div>
      )}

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

      <div className="editor-grid">
        {/* Sticky Preview Column (Mobile top + Desktop left) */}
        <div className={`editor-preview-sticky ${openSheet ? "compact" : ""}`}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", marginBottom: "0.5rem", flexWrap: "wrap" }}>
            <div className="segmented-control" role="group" aria-label="Post Size">
              <button
                type="button"
                className={`segmented-btn ${aspect === "1:1" ? "active" : ""}`}
                onClick={() => setAspect("1:1")}
              >
                1:1
              </button>
              <button
                type="button"
                className={`segmented-btn ${aspect === "4:5" ? "active" : ""}`}
                onClick={() => setAspect("4:5")}
              >
                4:5
              </button>
            </div>
            <div style={{ display: "flex", gap: "0.45rem", alignItems: "center" }}>
              {v1Url && post.current_version > 1 && (
                <button type="button" className="btn btn-sm" onClick={() => setCompareBefore((c) => !c)}>
                  {compareBefore ? "Current" : "Before"}
                </button>
              )}
              <div className="desktop-only-actions">
                <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void onDownload("png")}>
                  <Download size={16} aria-hidden="true" />
                  <span>Download</span>
                </button>
                <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void onShare()}>
                  <Share2 size={16} aria-hidden="true" />
                  <span>Share</span>
                </button>
              </div>
            </div>
          </div>

          {activePreviewUrl && (
            <div className="preview-frame" style={{ position: "relative" }}>
              <img
                src={activePreviewUrl}
                alt="Post preview"
                width={540}
                height={aspect === "4:5" ? 675 : 540}
                className="preview-img"
              />
              {updatingPreview && (
                <span
                  className="badge"
                  style={{ position: "absolute", bottom: 12, right: 12 }}
                >
                  Updating...
                </span>
              )}
            </div>
          )}
        </div>

        {/* Desktop Right Pane: Tabbed Tools */}
        <div className="editor-desktop-right">
          <Tabs.Root value={desktopTab} onValueChange={(v) => setDesktopTab(v as typeof desktopTab)}>
            <Tabs.List className="tabs-list" aria-label="Editor tools">
              <Tabs.Trigger value="look" className="tab-trigger">Looks</Tabs.Trigger>
              <Tabs.Trigger value="design" className="tab-trigger">Design</Tabs.Trigger>
              <Tabs.Trigger value="fix" className="tab-trigger">AI Fix</Tabs.Trigger>
              <Tabs.Trigger value="captions" className="tab-trigger">Captions</Tabs.Trigger>
              <Tabs.Trigger value="history" className="tab-trigger">History</Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="look">{renderLooksPanel()}</Tabs.Content>
            <Tabs.Content value="design">{renderDesignPanel()}</Tabs.Content>
            <Tabs.Content value="fix">{renderFixPanel()}</Tabs.Content>
            <Tabs.Content value="captions">{renderCaptionsPanel()}</Tabs.Content>
            <Tabs.Content value="history">{renderHistoryPanel()}</Tabs.Content>
          </Tabs.Root>
        </div>

        {/* Mobile Controls inside .editor-grid so sticky preview stays pinned above them */}
        <div className="editor-mobile-controls">
          {variants.length > 0 && renderLooksPanel()}

          <div className="editor-tool-chips" aria-label="Editor tools">
            <button type="button" className="btn editor-tool-chip" onClick={() => setOpenSheet("look")}>
              <Palette size={16} aria-hidden="true" />
              <span>Look</span>
            </button>
            <button type="button" className="btn editor-tool-chip" onClick={() => setOpenSheet("design")}>
              <Sliders size={16} aria-hidden="true" />
              <span>Design</span>
            </button>
            <button type="button" className="btn editor-tool-chip" onClick={() => setOpenSheet("fix")}>
              <Sparkles size={16} aria-hidden="true" />
              <span>Fix ({fixesLeft})</span>
            </button>
            <button type="button" className="btn editor-tool-chip" onClick={() => setOpenSheet("captions")}>
              <MessageSquare size={16} aria-hidden="true" />
              <span>Captions</span>
            </button>
            <button type="button" className="btn editor-tool-chip" onClick={() => setOpenSheet("history")}>
              <History size={16} aria-hidden="true" />
              <span>History</span>
            </button>
          </div>
        </div>
      </div>

      {/* Mobile Bottom Action Bar */}
      <div className="sticky-bottom-bar" role="region" aria-label="Download and Share">
        <button type="button" className="btn" disabled={busy} onClick={() => void onDownload("png")}>
          <Download size={18} aria-hidden="true" />
          <span>Download</span>
        </button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void onShare()}>
          <Share2 size={18} aria-hidden="true" />
          <span>Share</span>
        </button>
      </div>

      {/* Bottom Sheets (Vaul) */}
      <BottomSheet open={openSheet === "look"} title="Choose Look" onClose={() => setOpenSheet(null)}>
        {renderLooksPanel()}
      </BottomSheet>
      <BottomSheet open={openSheet === "design"} title="Adjust Design" onClose={() => setOpenSheet(null)}>
        {renderDesignPanel()}
      </BottomSheet>
      <BottomSheet open={openSheet === "fix"} title="Describe Fix" onClose={() => setOpenSheet(null)}>
        {renderFixPanel()}
      </BottomSheet>
      <BottomSheet open={openSheet === "captions"} title="Caption Options" onClose={() => setOpenSheet(null)}>
        {renderCaptionsPanel()}
      </BottomSheet>
      <BottomSheet open={openSheet === "history"} title="Version History" onClose={() => setOpenSheet(null)}>
        {renderHistoryPanel()}
      </BottomSheet>
      <BottomSheet open={openSheet === "save_fallback"} title="Save Image" onClose={() => setOpenSheet(null)}>
        <p style={{ marginTop: 0 }}>Long-press the image below and tap &ldquo;Save to Photos&rdquo;, or tap Download:</p>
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
