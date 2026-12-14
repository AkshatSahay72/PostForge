import { useEffect, useState } from "react";
import { api, TemplateItem } from "../api";

export function TemplatesPage({ embedded = false }: { embedded?: boolean }) {
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        setTemplates(await api.listTemplates());
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load templates");
      }
    })();
  }, []);

  return (
    <div className={embedded ? "" : "page-container"}>
      {!embedded && <h2>Templates</h2>}
      {error && <div className="error-box">{error}</div>}
      <div className="grid-2">
        {templates.map((t) => (
          <div key={t.slug} className="card">
            <h3 style={{ marginTop: 0 }}>{t.name}</h3>
            <p style={{ color: "var(--muted)", fontSize: "0.9rem" }}>{t.description}</p>
            <div style={{ fontSize: "0.8rem" }}>
              <strong>Slug:</strong> <code>{t.slug}</code> • <strong>Zones:</strong>{" "}
              {Object.keys(t.zones).join(", ")}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
