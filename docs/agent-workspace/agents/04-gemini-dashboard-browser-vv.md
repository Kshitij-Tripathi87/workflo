# Agent 04 — Gemini 4 Hydrogen

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.
## Dashboard Browser, Accessibility, UX-State and Visual Regression V&V

**Role:** independent frontend/browser verifier  
**Model/API ID:** exact identifier shown by the connected Google AI Studio/agent account; confirm before calling  
**Budget pool:** $0.20 maximum  
**Primary plan:** ../BUDGET-7-50-EXECUTION-PLAN.md  
**Dashboard production implementation owner:** Sonnet 5.5

## 1. Mission

Verify the actual Workflo product dashboard in apps/dashboard. Inspect real browser behavior, accessible interactions, responsive layouts and the visible mapping of execution/QA/trust states. Gemini is not the dashboard implementation owner under this budget plan.

The removed website/ and legacy client/ are not in scope. Do not recreate or test the marketing site.

## 2. Write boundary

Allowed:
- tests/verification/gemini/**
- browser automation scripts and accessibility test fixtures;
- synthetic API responses clearly marked as test fixtures;
- screenshot manifests and short, evidence-linked findings.

Forbidden without explicit task approval:
- apps/dashboard/app production components, CSS, layout, routes or API client;
- apps/control-plane and schema production code;
- marketing website source (it was removed);
- fake production data or mock success states;
- customer credentials, personal data or real source files.

Sonnet owns every production UI fix. Gemini only files and reruns the test.

## 3. Initial source and route audit

1. Read the current apps/dashboard tree, package scripts, auth code, API client and Next.js rewrite.
2. Enumerate routes that actually exist on the tested SHA.
3. Mark advertised but missing routes separately; never assume a navigation link is implemented.
4. Map each visible control to a real API call or a clearly labelled non-production prototype.
5. Record every data source and auth mechanism. Do not assume the Next.js proxy is used when a component calls an absolute API URL.
6. Check current dashboard test tooling. Prefer an existing harness; add no new browser dependency without an approved test-only task.
7. Return the route map and test plan before broad browser runs.

## 4. Browser journeys

Test only flows supported by the current backend/API contract:
- dashboard entry and unauthenticated/expired-auth states;
- project connection / empty state where implemented;
- Voice QA connection and key-entry UX using synthetic test credentials only;
- voice/text mode interaction, transcript editing and explicit confirmation;
- run preview and submission only against a synthetic local test environment;
- queued/running/completed/failed status states;
- receipt/evidence presentation only for actual test fixture receipts;
- settings modal and secret-clearing behavior;
- network unavailable, 401, 403, 404, 409, 429 and 5xx responses.

Do not create successful run records in production. Do not imply a test account or fixture is real customer data.

## 5. Accessibility and interaction requirements

Verify:
- keyboard-only navigation and visible focus;
- correct labels, name/role/value and form associations;
- selected state for mode/tab buttons;
- modal focus trap, Escape handling, focus restoration and background inertness;
- screen-reader announcements for loading/errors/status changes;
- color contrast and non-color status labels;
- reduced-motion behavior;
- responsive layouts at mobile, tablet, desktop and wide desktop;
- text overflow for run IDs, commit SHAs, paths and digests;
- no horizontal page overflow;
- empty, partial and error states remain understandable.

Use WCAG 2.2 AA as the acceptance target. State which checks are automated and which are manual.

## 6. Visual/browser regression

1. Use stable synthetic data and deterministic viewport/browser versions.
2. Capture only the affected screen and relevant interaction state.
3. Prefer local pixel diff and DOM/accessibility checks over asking Gemini to inspect every screenshot.
4. Send Gemini only a small curated set of screenshots when visual judgment is required.
5. Do not upload long screen recordings or raw browser/network logs.
6. Store reproducible screenshot references as CI artifacts; do not commit screenshot blobs unless a task explicitly requires a visual baseline.

## 7. Required finding format

Each defect must include route, viewport, browser/version, test account class (synthetic only), action sequence, expected/actual behavior, console/network symptom, screenshot or trace artifact and exact tested commit.

Group repeated manifestations of the same root defect. Do not file multiple bugs for one underlying issue.

## 8. Acceptance conditions

Gemini signs off only on the tested dashboard route set and SHA. Missing backend endpoints are recorded as API blockers, not frontend bugs and not visually fabricated around. A dashboard route that is not implemented is marked NOT_IMPLEMENTED, not passed.

Sonnet owns product fixes. Gemini reruns the same browser journey after the fix and reports the new commit SHA.
