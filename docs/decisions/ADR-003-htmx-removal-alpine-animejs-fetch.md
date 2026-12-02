# ADR-003: HTMX Removal in Favor of Django Templates, Alpine.js, Anime.js, and Vanilla `fetch()` JSON

- **Date**: 2026-11-30
- **Status**: `ACCEPTED`
- **Owner**: `system-architect`

## Context
The brownfield frontend loads `htmx.org@1.9.12` in `templates/base.html`, splits partial-HTML rendering into `HX-Request` branches inside `core/views/pages.py` (`HomeView`, `DashboardView`, `AnalyticsView`), loads `alpinejs@3.x.x` twice (once in `base.html`, again in `dashboard.html`, `my_links.html`, and `settings.html`), omits Anime.js, and contains dead controls (hardcoded dummy API key in `settings.html`, broken mobile nav links, unauthenticated modal redirects to `/`, and inline `onclick="..."` string interpolation). `REQ-09` requires complete HTMX removal (`htmx.org`, `hx-*`, `HX-Request`) while delivering live dashboard/analytics updates, UI animations, and working developer settings.

## Options Considered
1. **Django Server-Rendered Templates + Tailwind Play CDN + Single Alpine.js `3.14.8` + Anime.js `3.2.2` + Vanilla `fetch()` JSON**:
   - Remove `htmx.org` and all `hx-*` / `HX-Request` code paths.
   - Load `alpinejs@3.14.8` and `animejs@3.2.2` once in `templates/base.html` with `defer`.
   - Use Alpine reactive state + shared `apiFetch()` (`X-CSRFToken` header on unsafe methods) polling `/dashboard/stats/`, `/home/stats/`, `/api/links/`, `/api/links/<identifier>/stats/`, `/api/links/ai-suggest/`, and `/api/auth/api-keys/`.
   - Pass server data to JS exclusively via `{{ ...|json_script:"..." }}` or `data-*` attributes (removing inline `onclick="copyToClipboard('{{ ... }}')"`).
2. **Keep HTMX Alongside REST JSON Endpoints**:
   - *Rejected*: Violates `REQ-09` and `SPEC.md` explicitly forbidding HTMX anywhere in templates or views, and duplicates HTML fragment rendering alongside DRF JSON serialization.
3. **Full SPA Frontend (React / Vite)**:
   - *Rejected*: Out of scope for MVP (`SPEC.md` retains Django templates + CDN frontend stack) and adds a Node build toolchain.

## Decision
Remove HTMX completely and standardize on **Django Templates + Tailwind Play CDN + Alpine.js `3.14.8` + Anime.js `3.2.2` + Vanilla `fetch()` JSON**:
- **Single Script Loading**: `templates/base.html` loads `https://cdn.jsdelivr.net/npm/alpinejs@3.14.8/dist/cdn.min.js` (`defer`) and `https://cdn.jsdelivr.net/npm/animejs@3.2.2/lib/anime.min.js` (`defer`). Child templates remove duplicate Alpine `<script>` tags.
- **Explicit JSON Endpoints**: `GET /dashboard/stats/` and `GET /home/stats/` emit structured JSON instead of HTML partials; `dashboard.html` and `analytics.html` poll JSON every `10s` only when `document.visibilityState === 'visible'`.
- **Anime.js `3.2.2` Motion Helper**: Pin `v3.2.2` (not unpinned `v4`, which breaks global `anime(...)` syntax per `TECHNICAL_RESEARCH.md`) and wrap entrance, stat-card stagger, modal, and toast transitions with a `prefers-reduced-motion` guard.
- **XSS-Safe Attribute & `json_script` Data Passing**: Replace template interpolations inside `onclick="..."` and `checkout.html` `<script>` blocks with `data-copy-url` attributes and `json_script` elements.

## Consequences
- **Positive**: Eliminates double Alpine initialization bugs, removes dual HTML-partial vs JSON view branches, exercises the real DRF API from the UI (preventing API/UI contract drift), and mitigates inline script XSS vectors.
- **Trade-offs / Risks**: Browser Tailwind Play CDN executes JIT CSS compilation client-side; pinned external CDNs (`cdn.tailwindcss.com`, `cdn.jsdelivr.net`) require internet access in browser sessions unless vendored post-MVP.
- **Reversibility**: Clean JSON API separation lets any future React/Next.js frontend consume the exact same `/api/*` and `/dashboard/stats/` endpoints without backend rewrites.

---
*Last updated: 2026-11-30*
