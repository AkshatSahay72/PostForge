import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";

export function LoginPage() {
  const { setTokenAndLoad } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "invite">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await api.login(email, password)
          : await api.acceptInvite(inviteCode, email, password);
      await setTokenAndLoad(res.access_token);
      navigate(mode === "invite" ? "/onboarding" : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-container" style={{ maxWidth: 440, paddingTop: "3rem" }}>
      <div className="card">
        <h1 style={{ marginTop: 0 }}>PostForge</h1>
        <p style={{ color: "var(--muted)", marginTop: 0 }}>
          Branded social posts from your real product photos.
        </p>

        <div className="chip-row" style={{ marginBottom: "1rem" }}>
          <button
            type="button"
            className={`btn btn-sm ${mode === "login" ? "btn-primary" : ""}`}
            onClick={() => setMode("login")}
          >
            Sign In
          </button>
          <button
            type="button"
            className={`btn btn-sm ${mode === "invite" ? "btn-primary" : ""}`}
            onClick={() => setMode("invite")}
          >
            Have an Invite Code?
          </button>
        </div>

        {error && <div className="error-box">{error}</div>}

        <form onSubmit={onSubmit}>
          {mode === "invite" && (
            <div className="field">
              <label htmlFor="login-invite">Invite Code</label>
              <input
                id="login-invite"
                className="input"
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                placeholder="PF-XXXXXXXX"
                required
              />
            </div>
          )}
          <div className="field">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              className="input"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              className="input"
              type="password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button className="btn btn-primary" style={{ width: "100%" }} disabled={busy}>
            {busy ? "Please wait..." : mode === "login" ? "Sign In" : "Activate Account"}
          </button>
        </form>
      </div>
    </div>
  );
}
