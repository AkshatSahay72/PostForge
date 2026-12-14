import React, { useEffect, useState } from "react";
import { api, BrandProfile, LanguageCode } from "../api";
import { getThemeMode, setThemeMode, ThemeMode } from "../theme";

export function BrandPage() {
  const [brand, setBrand] = useState<BrandProfile | null>(null);
  const [themeMode, setLocalThemeMode] = useState<ThemeMode>(() => getThemeMode());
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        setBrand(await api.getBrand());
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load brand");
      }
    })();
  }, []);

  const onLogoChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setSaved(null);
    try {
      const res = await api.uploadLogo(file);
      setBrand((prev) =>
        prev
          ? {
              ...prev,
              logo_key: res.logo_key,
              logo_url: res.logo_url,
              primary_color: res.primary_color,
              secondary_color: res.secondary_color,
              accent_color: res.accent_color,
              on_primary: res.on_primary,
              on_secondary: res.on_secondary,
            }
          : prev
      );
      setSaved("Logo uploaded & colors extracted!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Logo upload failed");
    }
  };

  const onSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!brand) return;
    setError(null);
    setSaved(null);
    try {
      const updated = await api.updateBrand({
        primary_color: brand.primary_color,
        secondary_color: brand.secondary_color,
        accent_color: brand.accent_color,
        font_choice: brand.font_choice,
        business_type: brand.business_type,
        tone: brand.tone,
        phone: brand.phone,
        address: brand.address,
        tagline: brand.tagline,
        languages: brand.languages,
      });
      setBrand(updated);
      setSaved("Brand settings saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  };

  if (!brand) return <div className="page-container">Loading brand settings...</div>;

  return (
    <div className="page-container">
      <h2>Brand Settings</h2>
      {error && <div className="error-box">{error}</div>}
      {saved && <div className="card" style={{ background: "var(--ok-bg)", color: "var(--ok-text)" }}>{saved}</div>}

      <div className="card">
        <div className="field" style={{ marginBottom: 0 }}>
          <label htmlFor="theme-mode-select">App Theme</label>
          <div className="chip-row" role="radiogroup" aria-label="App Theme">
            {(["system", "light", "dark"] as ThemeMode[]).map((m) => (
              <button
                key={m}
                type="button"
                className={`btn ${themeMode === m ? "btn-primary" : ""}`}
                aria-pressed={themeMode === m}
                onClick={() => {
                  setLocalThemeMode(m);
                  setThemeMode(m);
                }}
              >
                {m === "system" ? "System" : m === "light" ? "Light" : "Dark"}
              </button>
            ))}
          </div>
        </div>
      </div>

      <form onSubmit={onSave} className="card">
        <div className="field">
          <label htmlFor="brand-logo-file">Shop Logo</label>
          {brand.logo_url && (
            <img src={brand.logo_url} alt="Shop logo" style={{ maxHeight: 80, display: "block", marginBottom: "0.5rem" }} />
          )}
          <input id="brand-logo-file" type="file" accept="image/png,image/jpeg,image/webp" onChange={onLogoChange} />
        </div>

        <div className="color-swatch-row" style={{ marginBottom: "1rem" }}>
          <label>
            Primary{" "}
            <input
              type="color"
              value={brand.primary_color}
              onChange={(e) => setBrand({ ...brand, primary_color: e.target.value })}
            />
          </label>
          <label>
            Secondary{" "}
            <input
              type="color"
              value={brand.secondary_color}
              onChange={(e) => setBrand({ ...brand, secondary_color: e.target.value })}
            />
          </label>
          <label>
            Accent{" "}
            <input
              type="color"
              value={brand.accent_color}
              onChange={(e) => setBrand({ ...brand, accent_color: e.target.value })}
            />
          </label>
        </div>

        <div className="grid-2">
          <div className="field">
            <label htmlFor="brand-display-font">Display Font</label>
            <select
              id="brand-display-font"
              className="select"
              value={brand.font_choice}
              onChange={(e) => setBrand({ ...brand, font_choice: e.target.value })}
            >
              <option value="Poppins">Poppins</option>
              <option value="Montserrat">Montserrat</option>
              <option value="Oswald">Oswald</option>
              <option value="BebasNeue">Bebas Neue</option>
              <option value="Anton">Anton</option>
              <option value="NotoSans">Noto Sans</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="brand-phone">Phone</label>
            <input
              id="brand-phone"
              className="input"
              value={brand.phone}
              onChange={(e) => setBrand({ ...brand, phone: e.target.value })}
            />
          </div>
        </div>

        <div className="grid-2">
          <div className="field">
            <label htmlFor="brand-category">What do you sell?</label>
            <input
              id="brand-category"
              className="input"
              value={brand.business_type}
              onChange={(e) => setBrand({ ...brand, business_type: e.target.value })}
              placeholder="e.g. Bakery, Boutique, Electronics, Cafe, Hardware"
            />
          </div>
          <div className="field">
            <label htmlFor="brand-tone">Brand Tone</label>
            <select
              id="brand-tone"
              className="select"
              value={brand.tone}
              onChange={(e) => setBrand({ ...brand, tone: e.target.value })}
            >
              <option value="friendly">Friendly</option>
              <option value="premium">Premium</option>
              <option value="bold">Bold</option>
              <option value="traditional">Traditional</option>
              <option value="playful">Playful</option>
            </select>
          </div>
        </div>

        <div className="field">
          <label htmlFor="brand-tagline">Tagline</label>
          <input
            id="brand-tagline"
            className="input"
            value={brand.tagline}
            onChange={(e) => setBrand({ ...brand, tagline: e.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor="brand-address">Address</label>
          <input
            id="brand-address"
            className="input"
            value={brand.address}
            onChange={(e) => setBrand({ ...brand, address: e.target.value })}
          />
        </div>

        <div className="field">
          <label>Default Languages</label>
          <div className="chip-row">
            {(["en", "hi", "pa"] as LanguageCode[]).map((l) => {
              const active = brand.languages.includes(l);
              return (
                <button
                  key={l}
                  type="button"
                  className={`btn btn-sm ${active ? "btn-primary" : ""}`}
                  onClick={() =>
                    setBrand({
                      ...brand,
                      languages: active
                        ? brand.languages.length > 1
                          ? brand.languages.filter((x) => x !== l)
                          : brand.languages
                        : [...brand.languages, l],
                    })
                  }
                >
                  {l.toUpperCase()}
                </button>
              );
            })}
          </div>
        </div>

        <button className="btn btn-primary" type="submit">
          Save Brand Settings
        </button>
      </form>
    </div>
  );
}
