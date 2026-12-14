export interface BrowserInsightResult {
  cutoutBlob: Blob | null;
  clientProfile: {
    category_guess?: string;
    confidence?: number;
    visible_text?: string[];
  } | null;
}

const CATEGORY_LABELS: Record<string, string[]> = {
  cement_steel: ["cement bag", "steel TMT bars", "paint bucket", "ceramic tiles", "hardware tools", "bricks"],
  hardware: ["cement bag", "steel TMT bars", "paint bucket", "ceramic tiles", "hardware tools", "plumbing pipe"],
  bakery: ["cake", "pastry", "bread loaf", "cookies box", "sweets box"],
  boutique: ["kurti", "saree", "dress", "handbag", "footwear"],
  electronics: ["smartphone", "laptop", "headphones", "television", "home appliance"],
  pharmacy: ["medicine box", "vitamin bottle", "skincare tube", "first aid kit"],
  cafe: ["coffee cup", "sandwich", "pastry", "cold beverage", "snack plate"],
  default: ["packaged product", "bottle or jar", "box", "clothing item", "hardware item", "food item"],
};

function labelsForBusiness(businessType: string): string[] {
  const key = businessType.toLowerCase();
  for (const [k, labels] of Object.entries(CATEGORY_LABELS)) {
    if (key.includes(k)) return labels;
  }
  return CATEGORY_LABELS.default;
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("timeout")), ms);
    promise.then(
      (val) => {
        window.clearTimeout(timer);
        resolve(val);
      },
      (err) => {
        window.clearTimeout(timer);
        reject(err);
      }
    );
  });
}

export async function runBrowserPhotoInsight(
  file: File,
  businessType: string,
  onProgress?: (msg: string) => void
): Promise<BrowserInsightResult> {
  // Heavy 180MB+ client-side ONNX/CLIP models are opt-in via VITE_ENABLE_BROWSER_AI=true
  // so mobile uploads stay instant (<1s) using fast server-side classical analysis.
  if (import.meta.env.VITE_ENABLE_BROWSER_AI !== "true") {
    return { cutoutBlob: null, clientProfile: null };
  }

  let cutoutBlob: Blob | null = null;
  const profile: { category_guess?: string; confidence?: number; visible_text?: string[] } = {};

  // 1. Optional client-side background removal
  try {
    onProgress?.("Removing background on device...");
    const { removeBackground } = await import("@imgly/background-removal");
    cutoutBlob = await withTimeout(removeBackground(file), 12000);
  } catch {
    cutoutBlob = null;
  }

  // 2. Optional zero-shot CLIP labelling
  try {
    onProgress?.("Identifying product...");
    const { pipeline } = await import("@huggingface/transformers");
    const classifier = await withTimeout(
      pipeline("zero-shot-image-classification", "Xenova/clip-vit-base-patch32"),
      15000
    );
    const url = URL.createObjectURL(file);
    try {
      const labels = labelsForBusiness(businessType);
      const preds = (await withTimeout(classifier(url, labels), 10000)) as Array<{
        label: string;
        score: number;
      }>;
      if (Array.isArray(preds) && preds[0]) {
        profile.category_guess = preds[0].label;
        profile.confidence = Number(preds[0].score.toFixed(3));
      }
    } finally {
      URL.revokeObjectURL(url);
    }
  } catch {
    // Graceful fallback to server-side analysis
  }

  // 3. Optional OCR behind VITE_ENABLE_BROWSER_OCR=true
  if (import.meta.env.VITE_ENABLE_BROWSER_OCR === "true") {
    try {
      onProgress?.("Reading label text...");
      const Tesseract = await import("tesseract.js");
      const res = await withTimeout(Tesseract.recognize(file, "eng"), 10000);
      const words = (res?.data?.text || "")
        .split(/\s+/)
        .map((w) => w.trim())
        .filter((w) => w.length >= 2 && w.length <= 24);
      if (words.length > 0) {
        profile.visible_text = words.slice(0, 6);
      }
    } catch {
      // Skip OCR on failure
    }
  }

  const hasProfile = Boolean(profile.category_guess || profile.visible_text?.length);
  return {
    cutoutBlob,
    clientProfile: hasProfile ? profile : null,
  };
}
