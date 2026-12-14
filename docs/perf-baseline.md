# Performance Baseline (Phase 0)

Measured before the UI/Performance redesign:

- **Initial JS bundle (`dist/assets/index-*.js`)**: `310.94 KB` raw / **`95.42 KB` gzipped** (no route-based code splitting; all pages bundled eagerly into `index-*.js`).
- **Main CSS bundle (`dist/assets/index-*.css`)**: `8.87 KB` raw / **`2.53 KB` gzipped**.
- **Targets after redesign**:
  - Initial JS `< 150 KB` gzipped (with route-based `React.lazy` splitting, TanStack Query, Radix primitives, and `vaul`).
  - Mobile LCP `< 2.5s` on warm backend.
  - Zero `184 MB` client ML downloads on upload (already gated behind `VITE_ENABLE_BROWSER_AI=true`).
  - Cached repeat-visit Home load via TanStack Query + `thumb_url` (`320px` WebP) + `GZipMiddleware`.
