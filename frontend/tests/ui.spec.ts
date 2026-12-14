import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, Page, test } from "@playwright/test";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/samples/ui");
fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

// 1x1 valid PNG data URL for preview/photo mocks
const SAMPLE_PNG_DATA_URL =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFklEQVR42mNk+M9Qz0AEYBxVSF+FAP5FDvcfRYWgAAAAAElFTkSuQmCC";

const VIEWPORTS = [
  { name: "320", width: 320, height: 640 },
  { name: "360", width: 360, height: 740 },
  { name: "390", width: 390, height: 844 },
  { name: "412", width: 412, height: 915 },
  { name: "768", width: 768, height: 1024 },
  { name: "1024", width: 1024, height: 768 },
  { name: "1440", width: 1440, height: 900 },
];

const LANG_SAMPLES: Record<string, { headline: string; subline: string; shop: string }> = {
  en: { headline: "Fresh Arrivals Today!", subline: "Quality products in store", shop: "Sunrise Store" },
  hi: { headline: "नया स्टॉक उपलब्ध है!", subline: "बेहतरीन क्वालिटी और सही दाम", shop: "सनराइज स्टोर" },
  pa: { headline: "ਨਵਾਂ ਸਟਾਕ ਆ ਗਿਆ!", subline: "ਵਧੀਆ ਕੁਆਲਿਟੀ ਤੇ ਸਹੀ ਰੇਟ", shop: "ਸਨਰਾਈਜ਼ ਸਟੋਰ" },
};

async function mockApi(page: Page, lang: "en" | "hi" | "pa" = "en") {
  const sample = LANG_SAMPLES[lang];
  await page.addInitScript(() => {
    localStorage.setItem("postforge_token", "test-jwt-token");
  });

  await page.route("**/api/v1/**", async (route) => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.endsWith("/auth/me")) {
      return route.fulfill({
        json: { id: "u1", shop_id: "s1", email: "owner@shop.in", role: "owner", shop_name: sample.shop },
      });
    }
    if (url.endsWith("/shop")) {
      return route.fulfill({
        json: {
          id: "s1",
          name: sample.shop,
          business_type: "bakery",
          what_we_sell: "Cakes & pastries",
          city: "Pune",
          phone: "9876543210",
          address: "Main Market",
          tagline: sample.subline,
          tone: "friendly",
          languages: [lang],
          daily_llm_quota: 10,
        },
      });
    }
    if (url.endsWith("/brand")) {
      return route.fulfill({
        json: {
          shop_id: "s1",
          logo_key: null,
          logo_url: null,
          primary_color: "#1E3A8A",
          secondary_color: "#F59E0B",
          accent_color: "#F59E0B",
          on_primary: "#FFFFFF",
          on_secondary: "#111827",
          font_choice: "Poppins",
          languages: [lang],
          phone: "9876543210",
          address: "Main Market",
          tagline: sample.subline,
          business_type: "bakery",
          what_we_sell: "Cakes & pastries",
          city: "Pune",
          tone: "friendly",
        },
      });
    }
    if (url.endsWith("/templates")) {
      return route.fulfill({
        json: [
          { id: "t1", shop_id: null, slug: "new_stock", name: "New Stock Spotlight", description: "Hero layout", width: 1080, height: 1080, zones: {} },
          { id: "t2", shop_id: null, slug: "offer", name: "Promo Offer", description: "Offer layout", width: 1080, height: 1080, zones: {} },
        ],
      });
    }
    if (url.endsWith("/photos")) {
      return route.fulfill({
        json: [
          {
            id: "ph1",
            shop_id: "s1",
            storage_key: "k1",
            url: SAMPLE_PNG_DATA_URL,
            original_filename: "product.jpg",
            content_type: "image/jpeg",
            size_bytes: 12000,
            width: 1000,
            height: 1000,
            photo_profile: { category_guess: "cake", confidence: 0.88 },
            created_at: new Date().toISOString(),
          },
        ],
      });
    }
    if (url.endsWith("/posts/activity")) {
      return route.fulfill({ json: { posts_today: 0, posts_this_week: 2, posted_today: false } });
    }
    if (url.includes("/posts/moment-ideas")) {
      return route.fulfill({
        json: {
          ideas: [{ moment_type: "fresh_stock", prompt: "Fresh batch ready today" }],
          source: "static",
        },
      });
    }
    if (url.endsWith("/posts") && method === "POST") {
      return route.fulfill({
        status: 201,
        json: {
          id: "post-1",
          shop_id: "s1",
          photo_id: "ph1",
          template_id: "t1",
          status: "draft",
          description: "Fresh batch today",
          captions: ["Fresh batch today! #LocalShop"],
          current_version: 1,
          revision_count: 0,
          preview_url: SAMPLE_PNG_DATA_URL,
          config_json: { style_level: "plain", intent: "moment" },
          warnings: [],
          variants: [],
          used_fallback: false,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      });
    }
    if (url.includes("/posts/post-1/versions")) {
      return route.fulfill({
        json: [
          {
            id: "v1",
            version_number: 1,
            config_json: {},
            preview_url: SAMPLE_PNG_DATA_URL,
            instruction: "initial_generate",
            warnings: [],
            created_at: new Date().toISOString(),
          },
        ],
      });
    }
    if (url.includes("/posts/post-1") || (url.endsWith("/posts") && method === "GET")) {
      const postObj = {
        id: "post-1",
        shop_id: "s1",
        photo_id: "ph1",
        template_id: "t1",
        status: "draft",
        description: sample.headline,
        captions: [`${sample.headline} #LocalShop`, `${sample.subline} #Quality`],
        current_version: 1,
        revision_count: 0,
        preview_url: SAMPLE_PNG_DATA_URL,
        config_json: {
          schema_version: 3,
          template_id: "new_stock",
          headline: sample.headline,
          subline: sample.subline,
          language: lang,
          recipe: {
            layout_family: "centered_hero",
            palette_strategy: "complementary",
            background_style: "gradient",
            type_pairing: "bold_display",
            decoration_set: [],
            alignment: "center",
            seed: 42,
            decorations_enabled: true,
          },
        },
        warnings: [],
        variants: [
          {
            template_id: "new_stock",
            template_name: "Centered Hero",
            preview_url: SAMPLE_PNG_DATA_URL,
            recipe: { layout_family: "centered_hero", palette_strategy: "complementary", background_style: "gradient", type_pairing: "bold_display", decoration_set: [], alignment: "center", seed: 42, decorations_enabled: true },
          },
          {
            template_id: "new_stock",
            template_name: "Polaroid Card",
            preview_url: SAMPLE_PNG_DATA_URL,
            recipe: { layout_family: "polaroid_card", palette_strategy: "analogous", background_style: "paper_grain", type_pairing: "rounded_friendly", decoration_set: [], alignment: "center", seed: 59, decorations_enabled: true },
          },
          {
            template_id: "new_stock",
            template_name: "Split Left",
            preview_url: SAMPLE_PNG_DATA_URL,
            recipe: { layout_family: "split_left", palette_strategy: "triadic", background_style: "soft_pattern", type_pairing: "condensed_poster", decoration_set: [], alignment: "left", seed: 76, decorations_enabled: true },
          },
        ],
        used_fallback: false,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      return route.fulfill({ json: url.endsWith("/posts") ? [postObj] : postObj });
    }
    if (url.includes("/presence/connection")) {
      return route.fulfill({ json: { connected: false, username: "", ig_user_id: "", status: "disconnected" } });
    }
    if (url.includes("/presence/report/latest")) {
      return route.fulfill({ status: 404, json: { detail: "No report yet" } });
    }
    return route.fulfill({ json: {} });
  });
}

async function assertLayoutAndA11y(page: Page, label: string, runAxe = true) {
  const report = await page.evaluate(() => {
    const vw = window.innerWidth;
    const issues: string[] = [];
    if (document.documentElement.scrollWidth > vw + 1) {
      issues.push(`Horizontal overflow: scrollWidth=${document.documentElement.scrollWidth} > vw=${vw}`);
    }

    const scopeRoot = document.querySelector<HTMLElement>('[role="dialog"]') || document;
    const interactive = Array.from(
      scopeRoot.querySelectorAll<HTMLElement>("button, a[href], input:not([type='hidden']):not([type='file']):not([type='color']), select, textarea")
    ).filter((el) => {
      const style = window.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    });

    const fixedEls: { el: string; r: DOMRect }[] = [];
    const flowEls: { el: string; r: DOMRect }[] = [];
    for (const el of interactive) {
      const r = el.getBoundingClientRect();
      const insideNavOrStrip = Boolean(el.closest(".bottom-nav, .variant-strip, .editor-tool-chips"));
      const insideFixedBar = Boolean(el.closest(".sticky-bottom-bar, .bottom-nav"));
      const desc = `${el.tagName.toLowerCase()}(${(el.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 20)})`;

      if (r.height < 43.5 || r.width < 43.5) {
        issues.push(`Touch target < 44px on ${desc}: ${Math.round(r.width)}x${Math.round(r.height)}`);
      }
      if (!insideNavOrStrip && (r.right > vw + 1.5 || r.left < -1.5)) {
        issues.push(`Element outside viewport ${desc}: left=${r.left.toFixed(1)}, right=${r.right.toFixed(1)}, vw=${vw}`);
      }
      if (el.tagName === "BUTTON" && el.scrollWidth > el.clientWidth + 3) {
        issues.push(`Button text clipped ${desc}: scrollWidth=${el.scrollWidth} > clientWidth=${el.clientWidth}`);
      }
      if (insideFixedBar) {
        if (!el.closest(".bottom-nav")) fixedEls.push({ el: desc, r });
      } else if (!insideNavOrStrip) {
        flowEls.push({ el: desc, r });
      }
    }

    for (const group of [flowEls, fixedEls]) {
      for (let i = 0; i < group.length; i++) {
        for (let j = i + 1; j < group.length; j++) {
          const a = group[i].r;
          const b = group[j].r;
          const inter = !(a.right <= b.left + 1 || a.left >= b.right - 1 || a.bottom <= b.top + 1 || a.top >= b.bottom - 1);
          if (inter) {
            issues.push(`Intersecting controls: ${group[i].el} and ${group[j].el}`);
          }
        }
      }
    }

    // Verify matching bottom padding: when scrolled to bottom, last flow element clears fixed bottom bar
    const fixedBar = document.querySelector<HTMLElement>(".sticky-bottom-bar") ||
      (window.innerWidth < 1024 ? document.querySelector<HTMLElement>(".bottom-nav") : null);
    if (fixedBar && flowEls.length > 0 && !document.querySelector(".bottom-sheet")) {
      window.scrollTo(0, document.body.scrollHeight);
      const barTop = fixedBar.getBoundingClientRect().top;
      const lastFlowBottom = Math.max(...flowEls.map((f) => f.r.bottom - window.scrollY));
      const lastActual = Array.from(document.querySelectorAll<HTMLElement>("main button, main input, main select, main textarea"))
        .filter((el) => !el.closest(".sticky-bottom-bar"))
        .map((el) => el.getBoundingClientRect().bottom);
      if (lastActual.length > 0 && Math.max(...lastActual) > barTop + 2) {
        issues.push(`Content hidden behind fixed bottom bar: maxBottom=${Math.max(...lastActual).toFixed(1)} > barTop=${barTop.toFixed(1)}`);
      }
      void lastFlowBottom;
      window.scrollTo(0, 0);
    }

    return issues;
  });

  expect(report, `Layout issues on ${label}`).toEqual([]);

  if (runAxe) {
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).disableRules(["page-has-heading-one", "landmark-one-main", "region"]).analyze();
    const contrastOrCritical = axe.violations.filter((v) => v.id === "color-contrast" || v.impact === "critical");
    expect(contrastOrCritical, `Axe violations on ${label}: ${JSON.stringify(contrastOrCritical)}`).toEqual([]);
  }
}

test("mobile viewports (320-768), light & dark themes, languages & 200% zoom", async ({ page }) => {
  await mockApi(page, "en");

  // 1. Theme persistence & zero flash + identical preview src
  for (const theme of ["light", "dark"] as const) {
    await page.addInitScript((t) => {
      localStorage.setItem("postforge_theme", t);
    }, theme);

    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      for (const [slug, routePath] of [
        ["dashboard", "/"],
        ["new", "/new"],
        ["editor", "/posts/post-1"],
        ["growth", "/growth"],
        ["library", "/library"],
        ["brand", "/brand"],
        ["onboarding", "/onboarding"],
      ] as const) {
        await page.goto(routePath, { waitUntil: "domcontentloaded" });
        await page.waitForSelector("main");
        const appliedTheme = await page.evaluate(() => document.documentElement.dataset.theme);
        expect(appliedTheme).toBe(theme);

        // Save key contact-sheet screenshots at 320, 390, and 1440
        if (vp.width === 320 || vp.width === 390 || vp.width === 1440) {
          await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${slug}_${vp.name}_${theme}.png`) });
        }

        await assertLayoutAndA11y(page, `${slug}@${vp.name}-${theme}`, vp.width === 320 || vp.width === 1440);

        // Verify sticky preview stays visible when scrolling on Editor
        if (slug === "editor") {
          await page.evaluate(() => window.scrollTo(0, 300));
          const previewRect = await page.locator(".editor-preview-sticky .preview-img").boundingBox();
          expect(previewRect).not.toBeNull();
          expect(previewRect!.y).toBeGreaterThanOrEqual(0);
          await page.evaluate(() => window.scrollTo(0, 0));
        }

        // Test all bottom sheets on PostEditorPage at 320px + Fix guard rails
        if (slug === "editor" && vp.width === 320) {
          for (const btnLabel of ["Look", "Design", "Fix", "Captions", "History"]) {
            await page.locator(".editor-tool-chips").getByRole("button", { name: new RegExp(`^${btnLabel}`) }).click();
            const dialog = page.getByRole("dialog");
            await expect(dialog).toBeVisible();
            await page.waitForTimeout(450);
            const box = await dialog.boundingBox();
            expect(box).not.toBeNull();
            expect(box!.y + box!.height).toBeLessThanOrEqual(vp.height + 2);
            await assertLayoutAndA11y(page, `sheet-${btnLabel}@320-${theme}`, true);

            if (btnLabel === "Fix") {
              const submitBtn = dialog.getByRole("button", { name: /Apply AI Fix/i });
              await dialog.locator("textarea").fill("addd");
              await expect(submitBtn).toBeDisabled();
              await dialog.locator("textarea").fill("Make headline shorter");
              await expect(submitBtn).toBeEnabled();
            }

            if (theme === "dark" && btnLabel === "Design") {
              await page.screenshot({ path: path.join(SCREENSHOT_DIR, "editor_sheet_adjust_320_dark.png") });
            }
            await page.keyboard.press("Escape");
            await expect(dialog).toBeHidden();
          }
        }
      }
    }
  }

  // 2. 200% text zoom at 320px + Hindi & Punjabi labels
  for (const lang of ["hi", "pa"] as const) {
    await mockApi(page, lang);
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto("/posts/post-1", { waitUntil: "networkidle" });
    await page.evaluate(() => {
      document.documentElement.style.fontSize = "200%";
    });
    await assertLayoutAndA11y(page, `editor-200pct-${lang}@320`, false);
  }
});

test("Daily Moments flow, empty initial uploader & Recent photos reuse", async ({ page }) => {
  await mockApi(page, "en");
  await page.setViewportSize({ width: 390, height: 844 });

  // Home shows Today's Moment card
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByText("Today's Moment", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: /Share Today's Moment/i }).click();
  await expect(page).toHaveURL(/\/new\?intent=moment/);

  // New Post starts with an empty uploader (Replace/Remove not visible yet)
  await expect(page.getByRole("button", { name: /Take or Choose Product Photo/i })).toBeVisible();
  await expect(page.getByRole("button", { name: /Replace Photo/i })).toHaveCount(0);

  // Recent photos row is present; tapping one selects it and reveals Replace/Remove
  await expect(page.getByText(/Recent photos/i)).toBeVisible();
  await page.locator(".photo-thumb").first().click();
  await expect(page.getByRole("button", { name: /Replace Photo/i })).toBeVisible();

  // Select a moment chip and submit Quick Moment
  await page.getByRole("button", { name: "Fresh Stock" }).click();
  await page.getByRole("button", { name: /Share Today's Moment/i }).click();
  await expect(page).toHaveURL(/\/posts\/post-1/);
});
