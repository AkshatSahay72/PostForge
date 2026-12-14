import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, BrandProfile, LanguageCode } from "../api";

export function OnboardingPage() {
  const navigate = useNavigate();
  const [shopName, setShopName] = useState("");
  const [whatWeSell, setWhatWeSell] = useState("");
  const [city, setCity] = useState("");
  const [tone, setTone] = useState("friendly");
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");
  const [tagline, setTagline] = useState("");
  const [languages, setLanguages] = useState<LanguageCode[]>(["en"]);
  const [brand, setBrand] = useState<BrandProfile | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const [s, b] = await Promise.all([api.getShop(), api.getBrand()]);
        setShopName(s.name);
        setWhatWeSell(b.what_we_sell || s.what_we_sell || (s.business_type !== "retail" ? s.business_type : ""));
        setCity(b.city || s.city || "");
        setTone(b.tone || s.tone || "friendly");
        setPhone(b.phone || s.phone);
        setAddress(b.address || s.address);
        setTagline(b.tagline || s.tagline);
        setLanguages(b.languages.length ? b.languages : ["en"]);
        setBrand(b);
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Failed to load profile");
      }
    })();
  }, []);

  const toggleLang = (lang: LanguageCode) => {
    setLanguages((prev) =>
      prev.includes(lang)
        ? prev.length > 1
          ? prev.filter((l) => l !== lang)
          : prev
        : [...prev, lang]
    );
  };

  const onLogoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErr(null);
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
      setMsg("Logo uploaded and brand colors extracted!");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Logo upload failed");
    }
  };

  const onSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api.updateShop({
        name: shopName,
        what_we_sell: whatWeSell,
        city,
        tone,
        phone,
        address,
        tagline,
        languages,
      });
      if (brand) {
        await api.updateBrand({
          what_we_sell: whatWeSell,
          city,
          tone,
          phone,
          address,
          tagline,
          languages,
          primary_color: brand.primary_color,
          secondary_color: brand.secondary_color,
          accent_color: brand.accent_color,
        });
      }
      navigate("/");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Save failed");
    }
  };

  return (
    <div className="page-container">
      <h2>Shop Onboarding</h2>
      {err && <div className="error-box">{err}</div>}
      {msg && <div className="card" style={{ background: "var(--ok-bg)" }}>{msg}</div>}

      <form onSubmit={onSave} className="card">
        <div className="field">
          <label htmlFor="onboard-shop-name">Shop Name</label>
          <input id="onboard-shop-name" className="input" value={shopName} onChange={(e) => setShopName(e.target.value)} required />
        </div>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="onboard-what-sell">What do you sell?</label>
            <input
              id="onboard-what-sell"
              className="input"
              value={whatWeSell}
              onChange={(e) => setWhatWeSell(e.target.value)}
              placeholder="e.g. Fresh cakes & pastries, Handmade kurtis, Mobile accessories"
            />
          </div>
          <div className="field">
            <label htmlFor="onboard-city">City</label>
            <input
              id="onboard-city"
              className="input"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              placeholder="e.g. Pune, Jaipur, Ludhiana"
            />
          </div>
        </div>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="onboard-tone">Brand Tone</label>
            <select id="onboard-tone" className="select" value={tone} onChange={(e) => setTone(e.target.value)}>
              <option value="friendly">Friendly</option>
              <option value="premium">Premium</option>
              <option value="bold">Bold</option>
              <option value="traditional">Traditional</option>
              <option value="playful">Playful</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="onboard-phone">Phone Number</label>
            <input id="onboard-phone" className="input" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765-43210" />
          </div>
        </div>
        <div className="field">
          <label htmlFor="onboard-tagline">Tagline</label>
          <input id="onboard-tagline" className="input" value={tagline} onChange={(e) => setTagline(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="onboard-address">Address</label>
          <input id="onboard-address" className="input" value={address} onChange={(e) => setAddress(e.target.value)} />
        </div>

        <div className="field">
          <label>Post Languages</label>
          <div className="chip-row">
            {(["en", "hi", "pa"] as LanguageCode[]).map((lang) => (
              <button
                key={lang}
                type="button"
                className={`btn btn-sm ${languages.includes(lang) ? "btn-primary" : ""}`}
                onClick={() => toggleLang(lang)}
              >
                {lang === "en" ? "English" : lang === "hi" ? "हिंदी (Hindi)" : "ਪੰਜਾਬੀ (Punjabi)"}
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <label htmlFor="onboard-logo-file">Upload Shop Logo (auto-extracts brand colors)</label>
          <input id="onboard-logo-file" type="file" accept="image/png,image/jpeg,image/webp" onChange={onLogoUpload} />
        </div>

        {brand && (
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
        )}

        <button className="btn btn-primary" type="submit">
          Save & Go to Dashboard
        </button>
      </form>
    </div>
  );
}
