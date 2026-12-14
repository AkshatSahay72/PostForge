export type LanguageCode = "en" | "hi" | "pa" | "hinglish";

export interface UserMe {
  id: string;
  shop_id: string;
  email: string;
  role: string;
  shop_name: string;
}

export type TextAmount = "minimal" | "normal" | "story";

export interface ShopFactItem {
  id: string;
  shop_id: string;
  text: string;
  category: string;
  source: string;
  status: "confirmed" | "suggested" | "rejected";
  created_at: string;
}

export interface ShopMemorySummary {
  recent_topics: string[];
  recent_products: string[];
  avoid_hooks: string[];
  days_since_last_post: number | null;
  suggested_angle: string;
  facts_version: number;
  summary_hash: string;
}

export interface ShopProfile {
  id: string;
  name: string;
  business_type: string;
  what_we_sell: string;
  city: string;
  phone: string;
  address: string;
  tagline: string;
  tone: string;
  languages: LanguageCode[];
  daily_llm_quota: number;
  last_style_level?: StyleLevel;
  last_text_amount?: TextAmount;
}

export interface BrandProfile {
  shop_id: string;
  logo_key: string | null;
  logo_url: string | null;
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  on_primary: string;
  on_secondary: string;
  font_choice: string;
  languages: LanguageCode[];
  phone: string;
  address: string;
  tagline: string;
  business_type: string;
  what_we_sell: string;
  city: string;
  tone: string;
}

export interface TemplateItem {
  id: string | null;
  slug: string;
  name: string;
  description: string;
  width: number;
  height: number;
  zones: Record<string, unknown>;
}

export interface PhotoProfileSummary {
  category_guess?: string;
  confidence?: number;
  cutout_available?: boolean;
  visible_text?: string[];
  [key: string]: unknown;
}

export type StyleLevel = "plain" | "simple" | "designed";
export type PostIntent = "promo" | "moment";
export type MomentType =
  | "bought_today"
  | "fresh_stock"
  | "behind_the_scenes"
  | "thank_you"
  | "shop_update"
  | "working_on"
  | "custom";

export interface ShopActivity {
  posts_today: number;
  posts_this_week: number;
  posted_today: boolean;
}

export interface MomentIdeaItem {
  moment_type: string;
  title?: string | null;
  prompt: string;
}

export interface PhotoItem {
  id: string;
  shop_id: string;
  storage_key: string;
  url: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  width: number;
  height: number;
  photo_profile?: PhotoProfileSummary | null;
  linked_post_count?: number;
  created_at: string;
}

export interface RenderWarning {
  code: string;
  zone: string | null;
  message: string;
}

export interface RecipeConfig {
  layout_family: string;
  palette_strategy: string;
  background_style: string;
  type_pairing: string;
  decoration_set: string[];
  alignment: "left" | "center" | "right";
  seed: number;
  decorations_enabled: boolean;
}

export interface PostVariantPreview {
  template_id: string;
  template_name: string;
  preview_url: string;
  thumb_url?: string | null;
  recipe?: RecipeConfig | null;
}

export interface IGConnectionStatus {
  connected: boolean;
  username: string;
  ig_user_id: string;
  status: string;
}

export interface PlanTaskItem {
  id: string;
  type: string;
  title: string;
  description: string;
  status: "pending" | "done";
  linked_template_id: string | null;
  prefill: Record<string, string>;
}

export interface WeeklyPlanItem {
  day: string;
  title: string;
  template_id: string;
  language: LanguageCode;
  prefill: { description: string };
}

export interface PresenceReportBundle {
  report_id: string;
  score: number;
  subscores: Record<string, unknown>;
  findings: { issue_code: string; severity: string; plain_summary: string }[];
  advice: {
    summary: string;
    top_actions: { issue_code: string; title: string; how_to: string }[];
    suggested_bio: string;
    caption_ideas: string[];
  };
  language: LanguageCode;
  confidence: "high" | "low";
  week_start: string;
  weekly_plan: WeeklyPlanItem[];
  tasks: PlanTaskItem[];
  whatsapp_tips: { title: string; tip: string }[];
  cached: boolean;
}

export interface PostItem {
  id: string;
  shop_id: string;
  photo_id: string;
  template_id: string;
  status: string;
  description: string;
  captions: string[];
  current_version: number;
  revision_count: number;
  preview_url: string;
  thumb_url?: string | null;
  config_json: Record<string, unknown>;
  warnings: RenderWarning[];
  variants?: PostVariantPreview[];
  used_fallback: boolean;
  suggested_facts?: ShopFactItem[];
  created_at: string;
  updated_at: string;
}

export interface PostVersionItem {
  id: string;
  version_number: number;
  config_json: Record<string, unknown>;
  preview_url: string;
  instruction: string;
  warnings: RenderWarning[];
  created_at: string;
}

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || "/api/v1";

export function getStoredToken(): string | null {
  return localStorage.getItem("postforge_token");
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem("postforge_token", token);
  } else {
    localStorage.removeItem("postforge_token");
  }
}

export type WakeListener = (waking: boolean) => void;
const wakeListeners = new Set<WakeListener>();

export function subscribeWakeStatus(listener: WakeListener): () => void {
  wakeListeners.add(listener);
  return () => wakeListeners.delete(listener);
}

function notifyWake(waking: boolean): void {
  wakeListeners.forEach((fn) => fn(waking));
}

export type ActiveRequestListener = (count: number) => void;
const activeReqListeners = new Set<ActiveRequestListener>();
let activeReqCount = 0;

export function subscribeActiveRequests(listener: ActiveRequestListener): () => void {
  activeReqListeners.add(listener);
  listener(activeReqCount);
  return () => activeReqListeners.delete(listener);
}

function changeActiveRequests(delta: number): void {
  activeReqCount = Math.max(0, activeReqCount + delta);
  activeReqListeners.forEach((fn) => fn(activeReqCount));
}

export async function pingHealth(): Promise<void> {
  const healthUrl = API_BASE.startsWith("http")
    ? `${new URL(API_BASE).origin}/health`
    : "/health";
  try {
    await fetchWithWakeRetry(healthUrl, { method: "GET" });
  } catch {
    // Non-fatal wake ping
  }
}

async function fetchWithWakeRetry(url: string, init: RequestInit): Promise<Response> {
  const backoffs = [2000, 4000, 6000];
  let slowTimer: number | undefined;
  let showedWake = false;

  const startSlowTimer = () => {
    slowTimer = window.setTimeout(() => {
      showedWake = true;
      notifyWake(true);
    }, 2500);
  };

  const clearSlowTimer = () => {
    if (slowTimer !== undefined) {
      window.clearTimeout(slowTimer);
      slowTimer = undefined;
    }
  };

  try {
    changeActiveRequests(1);
    startSlowTimer();
    for (let attempt = 0; attempt <= backoffs.length; attempt++) {
      try {
        const resp = await fetch(url, init);
        if ((resp.status === 502 || resp.status === 503 || resp.status === 504) && attempt < backoffs.length) {
          showedWake = true;
          notifyWake(true);
          await new Promise((r) => setTimeout(r, backoffs[attempt]));
          continue;
        }
        return resp;
      } catch (err) {
        if (attempt < backoffs.length) {
          showedWake = true;
          notifyWake(true);
          await new Promise((r) => setTimeout(r, backoffs[attempt]));
          continue;
        }
        throw err;
      }
    }
    throw new Error("Server unreachable");
  } finally {
    changeActiveRequests(-1);
    clearSlowTimer();
    if (showedWake) {
      notifyWake(false);
    }
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetchWithWakeRetry(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; shop_id: string; role: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  acceptInvite: (invite_code: string, email: string, password: string) =>
    request<{ access_token: string; shop_id: string; role: string }>("/auth/accept-invite", {
      method: "POST",
      body: JSON.stringify({ invite_code, email, password }),
    }),
  me: () => request<UserMe>("/auth/me"),
  getShop: () => request<ShopProfile>("/shop"),
  updateShop: (data: Partial<ShopProfile>) =>
    request<ShopProfile>("/shop", { method: "PATCH", body: JSON.stringify(data) }),
  listFacts: (status?: "confirmed" | "suggested" | "rejected") =>
    request<ShopFactItem[]>(status ? `/shop/facts?status=${status}` : "/shop/facts"),
  createFact: (payload: {
    text: string;
    category?: string;
    source?: "onboarding" | "owner_edit" | "suggested_confirmed";
    status?: "confirmed" | "suggested" | "rejected";
  }) => request<ShopFactItem>("/shop/facts", { method: "POST", body: JSON.stringify(payload) }),
  updateFact: (id: string, payload: { text?: string; category?: string; status?: "confirmed" | "suggested" | "rejected" }) =>
    request<ShopFactItem>(`/shop/facts/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteFact: (id: string) => request<void>(`/shop/facts/${id}`, { method: "DELETE" }),
  getMemory: () => request<ShopMemorySummary>("/shop/memory"),
  getBrand: () => request<BrandProfile>("/brand"),
  updateBrand: (data: Partial<BrandProfile>) =>
    request<BrandProfile>("/brand", { method: "PATCH", body: JSON.stringify(data) }),
  uploadLogo: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{
      logo_key: string;
      logo_url: string;
      primary_color: string;
      secondary_color: string;
      accent_color: string;
      on_primary: string;
      on_secondary: string;
    }>("/brand/logo", { method: "POST", body: fd });
  },
  listTemplates: () => request<TemplateItem[]>("/templates"),
  listPhotos: () => request<PhotoItem[]>("/photos"),
  uploadPhoto: (
    file: File,
    options?: { cutout?: Blob | null; clientProfile?: Record<string, unknown> | null }
  ) => {
    const fd = new FormData();
    fd.append("file", file);
    if (options?.cutout) {
      fd.append("cutout", options.cutout, "cutout.png");
    }
    if (options?.clientProfile) {
      fd.append("client_profile", JSON.stringify(options.clientProfile));
    }
    return request<PhotoItem>("/photos", { method: "POST", body: fd });
  },
  overridePhotoInsight: (id: string, categoryGuess: string) =>
    request<PhotoItem>(`/photos/${id}/insight`, {
      method: "PATCH",
      body: JSON.stringify({ category_guess: categoryGuess }),
    }),
  deletePhoto: (id: string, force = false) =>
    request<void>(`/photos/${id}?force=${force}`, { method: "DELETE" }),
  cleanupPhotos: (olderThanDays = 30) =>
    request<{ deleted_count: number; freed_bytes: number }>(
      `/photos/cleanup?older_than_days=${olderThanDays}`,
      { method: "POST" }
    ),
  listPosts: () => request<PostItem[]>("/posts"),
  getActivity: () => request<ShopActivity>("/posts/activity"),
  getMomentIdeas: (language: LanguageCode, useLlm = false) =>
    request<{ ideas: MomentIdeaItem[]; source: string }>(
      `/posts/moment-ideas?language=${encodeURIComponent(language)}&use_llm=${useLlm}`
    ),
  getPost: (id: string) => request<PostItem>(`/posts/${id}`),
  createPost: (payload: {
    photo_id: string;
    description: string;
    template_id?: string;
    language: LanguageCode;
    intent?: PostIntent;
    moment_type?: MomentType;
    style_level?: StyleLevel;
    show_date_stamp?: boolean;
    text_amount?: TextAmount;
  }) => request<PostItem>("/posts", { method: "POST", body: JSON.stringify(payload) }),
  revisePost: (id: string, instruction: string) =>
    request<PostItem>(`/posts/${id}/revise`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  adjustPost: (
    id: string,
    payload: {
      action: string;
      template_id?: string;
      language?: LanguageCode;
      recipe?: Partial<RecipeConfig>;
      style_level?: StyleLevel;
      show_date_stamp?: boolean;
      text_amount?: TextAmount;
      slots?: Record<string, unknown>;
    },
    signal?: AbortSignal
  ) =>
    request<PostItem>(`/posts/${id}/adjust`, {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }),
  listVersions: (id: string) => request<PostVersionItem[]>(`/posts/${id}/versions`),
  restoreVersion: (id: string, version: number) =>
    request<PostItem>(`/posts/${id}/restore/${version}`, { method: "POST" }),
  approvePost: (id: string) => request<PostItem>(`/posts/${id}/approve`, { method: "POST" }),
  downloadPostBlob: async (id: string, aspect: "1:1" | "4:5", format: "png" | "jpg") => {
    const token = getStoredToken();
    const resp = await fetch(
      `${API_BASE}/posts/${id}/download?aspect=${encodeURIComponent(aspect)}&format=${format}`,
      { headers: token ? { Authorization: `Bearer ${token}` } : {} }
    );
    if (!resp.ok) {
      throw new Error(`Download failed (${resp.status})`);
    }
    return await resp.blob();
  },
};

export const presenceApi = {
  getConnection: () => request<IGConnectionStatus>("/presence/connection"),
  getConnectUrl: () => request<{ auth_url: string; state: string }>("/presence/connect/url"),
  connect: (code: string) =>
    request<IGConnectionStatus>("/presence/connect", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  disconnect: (deleteSnapshots = true) =>
    request<void>(`/presence/disconnect?delete_snapshots=${deleteSnapshots}`, { method: "POST" }),
  sync: () => request<{ snapshot_id: string; source: string; media_count: number }>("/presence/sync", { method: "POST" }),
  submitQuestionnaire: (answers: Record<string, unknown>) =>
    request<Record<string, unknown>>("/presence/questionnaire", {
      method: "POST",
      body: JSON.stringify(answers),
    }),
  generateReport: (language: LanguageCode, forceRefresh = false) =>
    request<PresenceReportBundle>(
      `/presence/report?language=${encodeURIComponent(language)}&force_refresh=${forceRefresh}`,
      { method: "POST" }
    ),
  getLatestReport: () => request<PresenceReportBundle>("/presence/report/latest"),
  updateTaskStatus: (taskId: string, status: "pending" | "done") =>
    request<PlanTaskItem>(`/presence/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
};
