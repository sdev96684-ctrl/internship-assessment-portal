# Admin UI Architecture & Extension Guide

The Admin / HR portal uses **FastAPI + Jinja2 + vanilla JS** with a self-hosted design system (no React, no CDN calls, strict CSP, no inline event handlers).

## 1. Design Tokens (`app/static/css/tokens.css`)
- All colour, spacing, radius, shadow, and typography values live in `app/static/css/tokens.css`.
- `scripts/platform_audit.py` (`admin_ui` check) fails if any hex or `rgb()`/`rgba()` colour literal is added to `app/static/css/admin.css` outside `tokens.css`.
- All text/surface pairs meet **WCAG AA (>= 4.5:1)** and are verified by `tests/test_phase1_admin_shell.py` and `axe-core` in `tests/test_phase6_redesign_proof.py`.

## 2. How to Add a Navigation Entry (`app/admin_nav.py`)
1. Add a `NavItem(key=..., label=..., url=..., icon=..., group="menu" | "settings", feature_flag=...)` entry to `ADMIN_NAV_ITEMS` in `app/admin_nav.py`.
2. Every active `ADMIN_NAV_ITEMS` entry must have a registered route in `app/routers/admin.py` (enforced by `scripts/platform_audit.py`).
3. Use `feature_flag` for upcoming features (e.g. `enable_practical_queue`) so the item stays hidden until enabled.

## 3. How to Add an Admin Page
1. Create a template in `app/templates/admin/<page>.html` extending `admin/base.html`.
2. Import shared macros from `admin/components/macros.html` (`kpi_card`, `chip`, `avatar`, `progress_bar`, `score_bar`, `tabs`, `empty_state`, `error_state`, `pagination`, `icon`).
3. Return `**_admin_shell_ctx(db, active_nav="<key>", page_title="<Title>")` in the route context so sidebar active state and the top-bar notification badge populate automatically.
4. Keep all calculations in a service/view-model (`app/services/admin_view.py`, `dashboard_view.py`, `candidate_list_service.py`) — templates only render.
5. Never use inline JS event handlers (`onclick`, etc.) or `window.confirm`/`alert`; attach listeners in `app/static/js/admin/<page>.js`.

## 4. How to Add a Chart (`app/static/js/admin/charts.js`)
1. Render `<canvas id="<chart-id>" aria-label="..."></canvas>` inside `.chart-box`.
2. Include a `<script type="application/json" data-chart-for="<chart-id>">{...}</script>` block with `type`, `data`, and `options`.
3. `charts.js` automatically initializes vendored `Chart.js 4` (`app/static/vendor/chart.umd.min.js`) with the portal's vertical guide-line, donut centre-label, and rounded-bar plugins, respecting `prefers-reduced-motion`.
