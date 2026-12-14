import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  IGConnectionStatus,
  LanguageCode,
  PlanTaskItem,
  PresenceReportBundle,
  presenceApi,
} from "../api";

function ScoreRing({ score, delta }: { score: number; delta: number | null }) {
  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.max(0, Math.min(100, score)) / 100) * circumference;
  const color = score >= 75 ? "#10b981" : score >= 45 ? "#f59e0b" : "#ef4444";

  return (
    <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
      <svg width="110" height="110" viewBox="0 0 110 110" aria-label={`Growth score ${score}`}>
        <circle cx="55" cy="55" r={radius} fill="none" stroke="var(--border)" strokeWidth="10" />
        <circle
          cx="55"
          cy="55"
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth="10"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          strokeLinecap="round"
          transform="rotate(-90 55 55)"
        />
        <text x="55" y="60" textAnchor="middle" fontSize="24" fontWeight="800" fill="var(--text)">
          {score}
        </text>
      </svg>
      <div>
        <div style={{ fontSize: "1.15rem", fontWeight: 700 }}>Shop Growth Score</div>
        {delta !== null && (
          <div
            style={{
              fontSize: "0.95rem",
              fontWeight: 700,
              color: delta >= 0 ? "var(--success)" : "var(--danger)",
            }}
          >
            {delta >= 0 ? `↑ +${delta}` : `↓ ${delta}`} vs last check
          </div>
        )}
      </div>
    </div>
  );
}

export function GrowthPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [conn, setConn] = useState<IGConnectionStatus | null>(null);
  const [report, setReport] = useState<PresenceReportBundle | null>(null);
  const [language, setLanguage] = useState<LanguageCode>("en");
  const [showQuestionnaire, setShowQuestionnaire] = useState(false);
  const [showGuide, setShowGuide] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [q, setQ] = useState({
    has_bio: false,
    has_phone_in_bio: false,
    has_location_in_bio: false,
    has_link_in_bio: false,
    has_logo_dp: true,
    posts_per_week: "1",
    uses_reels_or_multi_photo: false,
    includes_phone_or_cta_in_captions: false,
    uses_local_hashtags: false,
    follower_band: "100_500",
  });

  const loadInitial = async () => {
    setError(null);
    try {
      const c = await presenceApi.getConnection();
      setConn(c);
      try {
        const latest = await presenceApi.getLatestReport();
        setReport(latest);
        setLanguage(latest.language);
      } catch {
        setReport(null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load Growth Coach");
    }
  };

  useEffect(() => {
    const oauthCode = searchParams.get("code");
    if (oauthCode) {
      void (async () => {
        setBusy(true);
        try {
          await presenceApi.connect(oauthCode);
          await presenceApi.sync();
          const rep = await presenceApi.generateReport(language, false);
          setReport(rep);
          setSearchParams({});
          setNotice("Instagram connected and your weekly plan is ready!");
        } catch (e) {
          setError(e instanceof Error ? e.message : "Instagram connect failed");
        } finally {
          setBusy(false);
          await loadInitial();
        }
      })();
      return;
    }
    void loadInitial();
  }, []);

  const onConnect = async () => {
    setBusy(true);
    setError(null);
    try {
      const { auth_url } = await presenceApi.getConnectUrl();
      window.location.href = auth_url;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start Instagram login");
      setBusy(false);
    }
  };

  const onSyncAndAnalyze = async (forceRefresh = false) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (conn?.connected) {
        await presenceApi.sync();
      }
      const rep = await presenceApi.generateReport(language, forceRefresh);
      setReport(rep);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate report");
    } finally {
      setBusy(false);
    }
  };

  const onDisconnect = async () => {
    setBusy(true);
    setError(null);
    try {
      await presenceApi.disconnect(true);
      setConn({ connected: false, username: "", ig_user_id: "", status: "disconnected" });
      setNotice("Disconnected. Your Instagram tokens and snapshots were deleted.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Disconnect failed");
    } finally {
      setBusy(false);
    }
  };

  const onSubmitQuestionnaire = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await presenceApi.submitQuestionnaire(q);
      const rep = await presenceApi.generateReport(language, true);
      setReport(rep);
      setShowQuestionnaire(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not analyze answers");
    } finally {
      setBusy(false);
    }
  };

  const toggleTask = async (task: PlanTaskItem) => {
    const nextStatus = task.status === "done" ? "pending" : "done";
    try {
      const updated = await presenceApi.updateTaskStatus(task.id, nextStatus);
      setReport((prev) =>
        prev ? { ...prev, tasks: prev.tasks.map((t) => (t.id === updated.id ? updated : t)) } : prev
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update task");
    }
  };

  const delta = typeof report?.subscores?.score_delta === "number" ? (report.subscores.score_delta as number) : null;

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", marginBottom: "0.85rem" }}>
        <h2 style={{ margin: 0 }}>My Growth</h2>
        <select
          className="select"
          style={{ width: "auto" }}
          value={language}
          onChange={(e) => setLanguage(e.target.value as LanguageCode)}
          aria-label="Coach language"
        >
          <option value="en">English</option>
          <option value="hinglish">Hinglish</option>
          <option value="hi">हिंदी (Hindi)</option>
          <option value="pa">ਪੰਜਾਬੀ (Punjabi)</option>
        </select>
      </div>

      {error && <div className="error-box">{error}</div>}
      {notice && <div className="card" style={{ background: "var(--ok-bg)" }}>{notice}</div>}

      {/* Connect Instagram / Privacy Card */}
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
          <div>
            <strong>
              {conn?.connected ? `Connected: @${conn.username}` : "Connect Your Instagram"}
            </strong>
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.88rem", color: "var(--muted)" }}>
              We only read your profile, recent posts, and view counts. PostForge never posts anything without your tap.
            </p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            {!conn?.connected ? (
              <>
                <button className="btn btn-primary" disabled={busy} onClick={onConnect}>
                  Connect Instagram
                </button>
                <button className="btn" disabled={busy} onClick={() => setShowQuestionnaire((s) => !s)}>
                  Skip &amp; Answer 9 Taps
                </button>
              </>
            ) : (
              <>
                <button className="btn btn-primary" disabled={busy} onClick={() => onSyncAndAnalyze(true)}>
                  {busy ? "Checking..." : "Refresh Report"}
                </button>
                <button className="btn btn-danger" disabled={busy} onClick={onDisconnect}>
                  Disconnect
                </button>
              </>
            )}
          </div>
        </div>

        <button
          type="button"
          className="btn btn-sm"
          style={{ marginTop: "0.75rem" }}
          onClick={() => setShowGuide((g) => !g)}
        >
          {showGuide ? "Hide Guide" : "How to switch to Business/Creator account"}
        </button>

        {showGuide && (
          <ol style={{ margin: "0.6rem 0 0", paddingLeft: "1.25rem", fontSize: "0.9rem" }}>
            <li>Open Instagram → Profile → Menu (☰) → <strong>Settings and privacy</strong>.</li>
            <li>Tap <strong>Account type and tools</strong> → <strong>Switch to professional account</strong>.</li>
            <li>Choose <strong>Business</strong>, select your shop category, and save.</li>
          </ol>
        )}
      </div>

      {/* Tap-based Questionnaire Fallback */}
      {showQuestionnaire && (
        <form onSubmit={onSubmitQuestionnaire} className="card">
          <h3 style={{ marginTop: 0 }}>Quick 9-Tap Shop Check</h3>
          {[
            ["has_bio", "Does your bio say what your shop sells?"],
            ["has_phone_in_bio", "Is your phone/WhatsApp number in your bio?"],
            ["has_location_in_bio", "Is your market or city name in your bio?"],
            ["has_link_in_bio", "Do you have a WhatsApp or Google Maps link in bio?"],
            ["has_logo_dp", "Is your shop logo or storefront your profile photo?"],
            ["uses_reels_or_multi_photo", "Do you post short videos or multi-photo posts?"],
            ["includes_phone_or_cta_in_captions", "Do your captions tell people to call or visit?"],
            ["uses_local_hashtags", "Do you add local city/market hashtags?"],
          ].map(([key, label]) => (
            <label
              key={key}
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.6rem",
                padding: "0.5rem 0",
                fontSize: "0.95rem",
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={Boolean(q[key as keyof typeof q])}
                onChange={(e) => setQ({ ...q, [key]: e.target.checked })}
                style={{ width: 20, height: 20 }}
              />
              <span>{label}</span>
            </label>
          ))}

          <div className="field" style={{ marginTop: "0.75rem" }}>
            <label>How many times do you post per week?</label>
            <select
              className="select"
              value={q.posts_per_week}
              onChange={(e) => setQ({ ...q, posts_per_week: e.target.value })}
            >
              <option value="0">Almost never (0)</option>
              <option value="1">1 time a week</option>
              <option value="2">2 times a week</option>
              <option value="3+">3 or more times a week</option>
            </select>
          </div>

          <button className="btn btn-primary" type="submit" disabled={busy} style={{ width: "100%" }}>
            {busy ? "Analyzing..." : "Get My Growth Plan"}
          </button>
        </form>
      )}

      {/* Report & Weekly Plan */}
      {report && (
        <>
          <div className="card">
            <ScoreRing score={report.score} delta={delta} />
            {report.confidence === "low" && (
              <span className="badge" style={{ marginTop: "0.5rem" }}>
                Estimate from quick check (connect Instagram for exact numbers)
              </span>
            )}
            <p style={{ fontSize: "1.05rem", marginBottom: 0 }}>{report.advice.summary}</p>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Top 3 Things To Do This Week</h3>
            {report.tasks.map((task) => (
              <div
                key={task.id}
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  gap: "0.75rem",
                  padding: "0.75rem 0",
                  borderBottom: "1px solid var(--border)",
                }}
              >
                <input
                  type="checkbox"
                  checked={task.status === "done"}
                  onChange={() => toggleTask(task)}
                  style={{ width: 22, height: 22, marginTop: 2 }}
                />
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 700, textDecoration: task.status === "done" ? "line-through" : "none" }}>
                    {task.title}
                  </div>
                  <div style={{ fontSize: "0.9rem", color: "var(--muted)" }}>{task.description}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => navigate("/new")}
                >
                  Do it
                </button>
              </div>
            ))}
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>This Week's 3 Post Ideas</h3>
            {report.weekly_plan.map((item, idx) => (
              <div
                key={idx}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.75rem",
                  padding: "0.75rem 0",
                  borderBottom: "1px solid var(--border)",
                  flexWrap: "wrap",
                }}
              >
                <div style={{ flex: 1, minWidth: 200 }}>
                  <span className="badge">{item.day}</span>{" "}
                  <strong>{item.title}</strong>
                  <div style={{ fontSize: "0.88rem", color: "var(--muted)", marginTop: "0.2rem" }}>
                    {item.prefill?.description}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    const p = item.prefill as Record<string, string> | undefined;
                    const params = new URLSearchParams({
                      template: item.template_id,
                      lang: item.language,
                      prefill: p?.description || "",
                    });
                    if (p?.intent) params.set("intent", p.intent);
                    if (p?.moment_type) params.set("moment_type", p.moment_type);
                    if (p?.style_level) params.set("style_level", p.style_level);
                    navigate(`/new?${params.toString()}`);
                  }}
                >
                  Create this post
                </button>
              </div>
            ))}
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Suggested Instagram Bio</h3>
              <p style={{ fontSize: "0.95rem", background: "#f8fafc", padding: "0.65rem", borderRadius: 8 }}>
                {report.advice.suggested_bio}
              </p>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => navigator.clipboard.writeText(report.advice.suggested_bio)}
              >
                Copy Bio
              </button>
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>WhatsApp-First Tips</h3>
              {report.whatsapp_tips.map((tip, idx) => (
                <div key={idx} style={{ marginBottom: "0.6rem" }}>
                  <strong style={{ fontSize: "0.92rem" }}>{tip.title}</strong>
                  <div style={{ fontSize: "0.85rem", color: "var(--muted)" }}>{tip.tip}</div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
