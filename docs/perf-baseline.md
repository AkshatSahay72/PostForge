# Performance Baseline & After-Redesign Report

## Phase 0 Baseline
- **Initial JS (`index-*.js`)**: `310.94 KB` raw / **`95.42 KB` gzipped** (eagerly bundled).
- **Main CSS**: `8.87 KB` raw / **`2.53 KB` gzipped**.
- **Upload overhead**: ~`184 MB` client ML download on first upload (fixed in `e341757`).

## Phase 4 After Redesign
- **Initial JS (`index-*.js`)**: **`129.15 KB` gzipped** (within `< 150 KB` budget, including TanStack Query, Radix Dialog/Tabs/DropdownMenu, `vaul`, and `lucide-react`).
- **Route-split chunks (gzipped)**:
  - `DashboardPage`: `4.23 KB`
  - `PostEditorPage`: `16.17 KB`
  - `GrowthPage`: `3.38 KB`
  - `NewPostPage`: `2.29 KB`
  - `OnboardingPage`: `1.70 KB`
  - `BrandPage`: `1.66 KB`
  - `PhotosPage`: `0.83 KB`
  - `TemplatesPage`: `0.49 KB`
  - `LibraryPage`: `0.42 KB`
- **Backend optimizations**:
  - `GZipMiddleware(minimum_size=500)` enabled.
  - `320px` WebP `thumb_url` generated for posts & variants.
  - Process-level `@lru_cache` on font loading (`_load_truetype_cached`) and decoded 1080px photo cache (`_decode_photo_rgb_cached`).
  - Batched `PostVersion` lookup in `list_posts` (eliminating N+1 queries).
  - `Cache-Control: public, max-age=31536000, immutable` on `/download`.
