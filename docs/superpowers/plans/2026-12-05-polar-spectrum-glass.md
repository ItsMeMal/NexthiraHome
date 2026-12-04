# Polar Spectrum Glass Shell Implementation Plan

> **For agentic workers:** Execute the steps in order and verify each before proceeding.

**Goal:** Apply the approved Polar Spectrum liquid-glass visual system to the real Nexthira Home app without changing its backend or established workflows.

**Architecture:** Keep the current FastAPI + vanilla HTML/CSS/JS stack. Load one new stylesheet after `app.css` so existing component structure and base styles remain intact; update the terminal renderer palette to match the dashboard tokens.

**Tech Stack:** HTML, CSS custom properties, vanilla JavaScript, FastAPI (unchanged).

**Spec:** Approved Polar Spectrum prototype and existing Nexthira Home UI in this conversation.

## Global Constraints

- Preserve every existing page, route, API contract, authentication flow, terminal lifecycle, and host action.
- Add no frontend framework, package, or runtime dependency.
- Keep current semantic colors consistent: violet for primary/selection, cyan for information, green for success, amber for warning, red for destructive/error.
- Keep data-dense surfaces readable; glass is for application chrome and elevated surfaces, not a blur layer over every text row.
- Preserve desktop and mobile navigation behavior.

## Review Focus

- Mobile sidebar must open/close without pushing the page or creating blank vertical space.
- Glass surfaces must remain usable when `backdrop-filter` is unavailable.
- Terminal colors must match the dashboard while retaining readable ANSI output and xterm selection.
- Long file paths, logs, and table rows must remain scrollable without clipping the whole page.
- Keyboard focus, disabled controls, and reduced-motion preferences must remain visible and respected.

## Tasks

1. Add `web/polar-spectrum.css` after the existing stylesheet. Define the semantic palette, layered glass surfaces, shared component states, page-specific treatments, responsive adjustments, and reduced-motion/fallback behavior.
2. Update `web/index.html` theme-color and static asset cache versions; load the new stylesheet without changing page markup or script order.
3. Update the xterm theme in `web/app.js` to use the same violet/cyan/green/amber/red semantic palette.
4. Verify CSS syntax/structure, run the repository validation workflow commands, inspect the diff, and open a focused pull request against `main`.
