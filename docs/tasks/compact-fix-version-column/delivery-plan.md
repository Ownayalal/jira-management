# Compact fix-version column with readable wrapping

Status: Approved by the user's `yes please`, implemented, browser-verified and applied locally. Both scoped files are modified in the original checkout; branch and index are preserved. No commit or push occurred. See evidence.md.

## Goal and evidence

Operators should be able to read complete fix-version names in the main ticket table without the column occupying excessive horizontal space. Long or multiple names should wrap onto additional lines, as explicitly requested on 30 November 2026.

The screenshot shows the fix-version column occupying a large fraction of the visible table. Current CSS sets `td.fixv{white-space:nowrap}` and leaves its Tom Select wrapper without a column-specific width constraint. The header also inherits nowrap. The table uses automatic layout, so long content can enlarge the column. Column drag code changes column order, not widths.

Local UI/UX Pro Max search, `long text wrapping` in domain ux, returned the Web Layout / Long Token Wrapping guidance: allow wrapping and shrinking without applying break-all to ordinary prose. This supports a narrow bounded cell with natural wrapping and overflow-wrap for unbroken names.

## Focused design and implementation

Use an approximately 200 CSS-pixel fix-version column, including cell padding. Keep short names on one line when they fit. Long and comma-separated multiple names wrap naturally without ellipsis or hidden text; unusually long unbroken names may break to avoid overflow. Keep the existing change dropdown underneath, constrained to the same compact content width. Allow the header to wrap as needed. Preserve the existing font, colors, editing behavior, dropdown options and confirmation/error states.

See proposed-ui.html for a static illustrative preview of short, long, multiple and absent versions. At mobile widths, retain the existing horizontally scrollable table; the compact column and wrapped names use the same behavior. Dropdown menus may remain wider than the closed control through the existing viewport-aware positioning. Do not redesign the table or change Jira values.

The explicit multi-line request rules out truncation with ellipsis. Automatically hiding the edit control or adding a new popover is unnecessary for the requested layout change.

## Change scope

- Repositories: one, `/Users/mac/Desktop/folder/jira-management`, which owns this local table and styles.
- UI-only: Yes; scoped CSS and, if required, a semantic header class in app/templates/index.html.
- Backend changes: None. Existing rendering/API behavior remains unchanged.
- Database schema migrations: None. Data migrations/seeds: None. Live database reads/writes: None.
- Environment/configuration changes: None. Deployment order: None; local source update.
- Expected source files: static/css/app.css and app/templates/index.html only. Task evidence and local fixture scripts are documentation/test artifacts.
- No dependency installation, service restart, live Jira mutation, ticket assignment or external message.
- Exact Jira tickets proposed: 0, retaining the previously approved repository-specific local-app exception.
- Approval status: Approved and completed locally within the listed two-file scope.

## Execution and verification

Original checkout is clean at 5992bd1e89768b1f97e7d60f242375e1995ed683. Fresh fetch of origin/develop succeeded at b2f0adec38dc07d20729bd08c34aea0007a1b1bd. Preserve the original branch/index. After approval, create a distinct isolated worktree from refreshed origin/develop, carrying the current committed application baseline from 5992bd1 so all earlier completed fixes remain intact. Record the baseline and review only this task's delta.

Use the actual app with mocked Jira data to reproduce the excessive width before the CSS change, then verify approximately 200px width and complete wrapped text for short/long/multiple/unbroken/empty names. Check the native select fallback and Tom Select control, desktop and a narrow mobile viewport, reordered columns and opening/cancelling the version dropdown without Jira writes. Run relevant existing checks and whitespace validation. Do not add a CSS-string assertion that merely mirrors implementation. Record process/window/target ownership and clean only task-owned fixtures/tabs afterward.

After verification, apply only the scoped delta to the original checkout after no-intervening-edit checks. No staging, commit, push, PR, merge, deployment or shared-service restart is included. Retain evidence and report browser-emulation versus actual-device verification honestly.
