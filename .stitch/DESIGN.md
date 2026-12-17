# Design System: GV Ops Dark — Precision NOC Cockpit

## 1. Visual Theme & Atmosphere
A focused, low-fatigue operational cockpit for L1 Technical Support and NOC night shifts (`19:00-03:00`), engineered to run comfortably side-by-side with a browser (Teams, Backoffice, Excel Online). Clinical, tactile, keyboard-first, with high signal-to-noise ratio, crisp 1px hairline borders, and zero clutter. Density is calibrated at **7/10** (compact enough for fast logging without crowding readable reply previews). Designed to translate faithfully into a native PySide6 desktop app (with a matching Light toggle variant).

## 2. Color Palette & Roles
Cool-neutral charcoal/slate base paired with a single calibrated emerald accent. Status colors are strictly restricted to badges and QA guardrail banners.

- **Obsidian Canvas** (`#0F1115`) — Application background and navigation rail backdrop
- **Slate Panel Surface** (`#161920`) — Primary panels, form containers, scenario list
- **Raised Control Surface** (`#1E222B`) — Input fields, inactive filter chips, row hover states
- **Hairline Border** (`#272C37`) — 1px structural dividers and control outlines
- **Crisp Off-White Ink** (`#EDEFF4`) — Headings, active labels, input values
- **Muted Slate Ink** (`#939BAE`) — Form labels, scenario summaries, metadata
- **Steel Hint Ink** (`#646C7E`) — Placeholders, shortcut badges (`Ctrl+K`)
- **Signal Emerald (Primary Accent)** (`#10B981`, hover `#0EA572`, tint `rgba(16,185,129,0.14)`) — Primary CTAs (`Copy Excel A-P`, `Copy Reply`), focus rings, active selection bar, `Closed`/`Pass` badges
- **Amber Caution (Status Only)** (`#E5A93C`, bg `rgba(229,169,60,0.12)`) — `Pending`/`In Progress` pills and Evolution 5k warnings
- **Crimson Guard (Status Only)** (`#E05A5A`, bg `rgba(224,90,90,0.12)`) — Critical QA alerts (un-escalated money case, unfilled placeholders)
- **Sky Escalation (Status Only)** (`#3B82F6`, bg `rgba(59,130,246,0.12)`) — `Escalated` / `Provider` status pills

## 3. Typography Rules
- **Headings & UI:** `Geist` (SemiBold 600, tight tracking `-0.02em`; `18px` page title, `14px` section header)
- **Body & Labels:** `Geist` (Regular 400 / Medium 500; `13px` inputs/prose, `11px` uppercase tracked labels `+0.06em`)
- **Monospace:** `JetBrains Mono` (Medium 500, tabular numerals) — strictly for Ticket IDs, Player/Round/Session IDs, BRT/UTC clocks, EUR/USD amounts, Excel ranges (`A-P`, `AS-AZ`), and shortcuts
- **Banned:** `Inter`, generic serifs, oversized display text.

## 4. Component Stylings
- **Buttons:** `6px` radius, flat surface, no outer glow. Primary CTA uses Signal Emerald (`#10B981`) with deep ink (`#071A12`). Secondary buttons use Raised Control Surface (`#1E222B`) with `1px` border (`#272C37`).
- **Inputs & Comboboxes:** `6px` radius, `#1E222B` fill, `1px` `#272C37` border, label strictly above input, `1px` Emerald focus ring. Monospace font for IDs and timestamps.
- **Panels:** `8px` radius, `#161920` surface, `1px` `#272C37` border — tonal separation and crisp dividers instead of drop shadows.
- **Scenario Rows:** Compact list items with hairline separators, `2px` left Emerald active bar, `4px` category tags.
- **QA Guardrail Banners:** Full-width inline alert strip (`6px` radius, `3px` left Amber or Crimson stripe) right above the sticky action footer.
- **Sticky Action Bar:** Bottom workspace bar grouping one-click buttons (`Copy Reply for Teams`, `Copy Excel A-P`, `Copy Follow-up AS-AZ`, `Save to Shift`) with inline keyboard shortcut hints.

## 5. Layout Principles
- **Split-Screen Ready:** Designed for `1280px–1440px` desktop and comfortable down to `900px` half-screen.
- **Navigation Shell:** Slim fixed left sidebar (`196px` or icon-collapsed) with live BRT/UTC clock, Shift switcher (`19:00-03:00` / `Other`), and Dark/Light toggle pinned at the bottom.
- **Asymmetric Two-Pane Workspace:** Left pane (~32%) for instant scenario picker or shift queue; right pane (~68%) for case form, dynamic variable bar, reply preview, conditional `AS-AZ` follow-up panel, and sticky action footer.
- **Clean Zones:** No overlapping elements; optional `Q-Z` fields tucked in a collapsible accordion.

## 6. Anti-Patterns (Banned)
- No emojis anywhere (crisp monochrome stroke icons only)
- No `Inter` font, no pure `#000000` black, no purple/neon gradients or outer glows
- No invented vanity KPI cards or fake uptime stats
- No overlapping overlays or floating input labels
