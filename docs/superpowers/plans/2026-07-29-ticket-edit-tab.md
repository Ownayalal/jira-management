# Ticket Edit Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a dedicated browser-tab page for editing a Jira ticket description without blocking the main ticket list.

**Architecture:** Add a FastAPI HTML route for `/ticket/{key}/edit`, a focused Jinja template, and a small JS file that reuses existing API endpoints. The existing detail modal gets an `Open in tab` action that links to the new route.

**Tech Stack:** FastAPI, Jinja templates, vanilla JavaScript, existing Jira API endpoints.

## Global Constraints

- Keep the editor lightweight; do not reintroduce Tiptap or any bundled rich editor.
- Reuse `/api/issue/{key}`, `/api/summary`, `/api/description`, and `/api/attach`.
- Preserve existing main-list modal behavior.

---

### Task 1: Dedicated Ticket Edit Page

**Files:**
- Create: `app/templates/ticket_edit.html`
- Create: `static/js/ticket_edit.js`
- Modify: `app/routes/views.py`
- Modify: `app/templates/index.html`
- Modify: `static/js/app.js`
- Test: `tests/test_smoke.py`

**Interfaces:**
- Consumes: `GET /api/issue/{key}`, `POST /api/summary`, `POST /api/description`, `POST /api/attach`
- Produces: `GET /ticket/{key}/edit`, `openDescEditTab()`

- [ ] **Step 1: Add smoke tests**

Check that `/ticket/YOBO-1/edit` renders, includes `ticket_edit.js`, and that the main app exposes the open-in-tab action.

- [ ] **Step 2: Add route and template**

Create a minimal edit page with summary input, description textarea, attachment dropzone, Jira link, save button, and close/back affordance.

- [ ] **Step 3: Add page JavaScript**

Load issue detail, populate fields, save summary/description, upload queued attachments, and show success/error toasts.

- [ ] **Step 4: Add modal entry point**

Add `Open in tab` button in the existing details modal and implement `openDescEditTab()` in `static/js/app.js`.

- [ ] **Step 5: Verify**

Run `node --check static/js/app.js`, `node --check static/js/ticket_edit.js`, and `.venv/bin/python -m pytest -q`.
