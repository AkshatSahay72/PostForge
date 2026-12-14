import React, { useEffect, useState } from "react";
import { api, ShopFactItem } from "../api";

const QUICK_PROMPTS = [
  { category: "who", label: "Who runs the shop", placeholder: "e.g. Family-run shop opened by Ramesh & sons" },
  { category: "landmark", label: "Landmark / Area", placeholder: "e.g. Opposite Clock Tower, Model Town" },
  { category: "specialty", label: "What customers love", placeholder: "e.g. Same-day local delivery & custom gift packing" },
  { category: "what_we_sell", label: "Key products", placeholder: "e.g. Fresh mithai, dry fruits & festive hampers" },
];

export function AboutShopPage() {
  const [facts, setFacts] = useState<ShopFactItem[]>([]);
  const [newText, setNewText] = useState("");
  const [newCategory, setNewCategory] = useState("general");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    try {
      setFacts(await api.listFacts());
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load shop facts");
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const onAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newText.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const created = await api.createFact({
        text: newText.trim(),
        category: newCategory,
        source: "owner_edit",
        status: "confirmed",
      });
      setFacts((prev) => [created, ...prev.filter((f) => f.id !== created.id)]);
      setNewText("");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not save fact");
    } finally {
      setBusy(false);
    }
  };

  const onConfirm = async (id: string, status: "confirmed" | "rejected") => {
    setErr(null);
    try {
      const updated = await api.updateFact(id, { status });
      setFacts((prev) => prev.map((f) => (f.id === id ? updated : f)));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Update failed");
    }
  };

  const onSaveEdit = async (id: string) => {
    if (!editText.trim()) return;
    setErr(null);
    try {
      const updated = await api.updateFact(id, { text: editText.trim(), status: "confirmed" });
      setFacts((prev) => prev.map((f) => (f.id === id ? updated : f)));
      setEditingId(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Save failed");
    }
  };

  const onDelete = async (id: string) => {
    setErr(null);
    try {
      await api.deleteFact(id);
      setFacts((prev) => prev.filter((f) => f.id !== id));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Delete failed");
    }
  };

  const suggested = facts.filter((f) => f.status === "suggested");
  const confirmed = facts.filter((f) => f.status === "confirmed");

  return (
    <div className="page-container">
      <h2>About Your Shop</h2>
      <p style={{ color: "var(--text-muted)", marginTop: "-0.3rem" }}>
        Confirmed facts help PostForge write real, personalized stories without guessing.
      </p>
      {err && <div className="error-box">{err}</div>}

      {suggested.length > 0 && (
        <div className="card" style={{ borderColor: "var(--primary)", background: "var(--primary-soft)" }}>
          <h3 style={{ marginTop: 0 }}>Suggested from your recent posts</h3>
          {suggested.map((f) => (
            <div key={f.id} style={{ display: "flex", alignItems: "center", gap: "0.5rem", padding: "0.45rem 0", flexWrap: "wrap" }}>
              <span style={{ flex: 1, minWidth: 180 }}>{f.text}</span>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => onConfirm(f.id, "confirmed")}>
                Confirm
              </button>
              <button type="button" className="btn btn-sm" onClick={() => onConfirm(f.id, "rejected")}>
                Reject
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Quick Tap Prompts</h3>
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", marginBottom: "0.75rem" }}>
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp.category}
              type="button"
              className={`btn btn-sm ${newCategory === qp.category ? "btn-primary" : ""}`}
              onClick={() => setNewCategory(qp.category)}
            >
              {qp.label}
            </button>
          ))}
        </div>
        <form onSubmit={onAdd} style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 200 }}
            value={newText}
            onChange={(e) => setNewText(e.target.value)}
            placeholder={QUICK_PROMPTS.find((q) => q.category === newCategory)?.placeholder || "Add a true fact about your shop..."}
            maxLength={240}
          />
          <button type="submit" className="btn btn-primary" disabled={busy || !newText.trim()}>
            Add Fact
          </button>
        </form>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Confirmed Shop Facts ({confirmed.length})</h3>
        {confirmed.length === 0 ? (
          <p style={{ color: "var(--text-muted)" }}>No confirmed facts yet. Add a few above!</p>
        ) : (
          confirmed.map((f) => (
            <div key={f.id} style={{ padding: "0.55rem 0", borderBottom: "1px solid var(--border)", display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
              {editingId === f.id ? (
                <>
                  <input className="input" style={{ flex: 1 }} value={editText} onChange={(e) => setEditText(e.target.value)} />
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => onSaveEdit(f.id)}>Save</button>
                  <button type="button" className="btn btn-sm" onClick={() => setEditingId(null)}>Cancel</button>
                </>
              ) : (
                <>
                  <div style={{ flex: 1, minWidth: 180 }}>
                    <div>{f.text}</div>
                    <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{f.category} • {f.source}</div>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={() => { setEditingId(f.id); setEditText(f.text); }}>
                    Edit
                  </button>
                  <button type="button" className="btn btn-sm btn-danger" onClick={() => onDelete(f.id)}>
                    Delete
                  </button>
                </>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
