# Support Prod Testing in Jira Management

Status: completed locally after the user's "pelase preoceed" approval. Nine verified source/test/documentation files were applied to the original checkout. No live Jira writes, commits or pushes occurred.

## Completed verification

146 pytest cases passed, including the 24-case JavaScript suite, both in the isolated worktree and after applying the fix to the original checkout. JavaScript syntax and Git whitespace checks passed. Mocked browser checks passed on the ticket list, workload and versions pages with no JavaScript errors; selecting Prod Testing from Ready for Code Review performed all four required transitions and stopped exactly at Prod Testing. Required server and test-browser resources were cleaned up and their exit/absence verified. See evidence.md and task-brief.md.

Browser verification also exposed Jinja's default sorting of object keys. The status palette now travels to the page as an ordered array of name/color pairs and is rebuilt with Object.fromEntries. This preserves the approved workflow ordering in inline editors and client-side sorting. The additional template edit is within the approved status-display scope; no new repository, database or environment/configuration change was needed.

## Outcome

The local Jira Management app should display, filter, select and reach the newly added Prod Testing status. Existing explicit destination moves should continue to work through Jira's permitted intermediate steps and stop at the selected destination.

## Verified findings

- Live YOBO project metadata exposes Prod Testing, status ID 11002, with description "Deployed to production; production testing is pending or in progress." It belongs to the In Progress category and is available for the project's issue types.
- Read-only search found existing issues in Prod Testing, including YOBO-3941. Its current available transitions include Passed Prod Test (351) to Prod Tested, Need Fix (361) to Need to Fix, Blocked and Cancelled.
- Live YOBO-3977, currently Ready for Deploy, offers Deployed to Prod (181) to Prod Testing, Need Fix (301) to Need to Fix, Blocked and Cancelled. The new forward segment Ready for Deploy -> Prod Testing -> Prod Tested is verified from current issue transition menus; neither transition was executed.
- `app/jira_client.py:1120` defines a fixed `DONE_FORWARD_PATH` without Prod Testing. `_next_forward_transition` ignores destinations absent from this path; `_do_transition` also refuses indirect moves whose requested target is absent from it. This is the confirmed code gap.
- `STATUS_COLORS` and the frontend forward hint also omit Prod Testing. Metadata discovery already adds unknown statuses to the UI, but appends them after the known workflow statuses, including Done and Cancelled.
- Offline reproduction: a mocked Ready for Deploy menu offering Prod Testing cannot reach Prod Tested or Pending Verification. A request from Ready for Code Review to Prod Testing also fails before any transition. A direct Ready for Deploy to Prod Testing move succeeds in the same mock.
- Main checkout SHA: bf28a5ca47fa136e36e997bbd525c3e21f61aff1. Fresh origin/develop: b2f0adec38dc07d20729bd08c34aea0007a1b1bd. Application source and tests are identical between these revisions; main additionally contains historical planning documentation.
- Existing offline suite: 131 Python tests and 22 JavaScript tests passed. The transition fixture uses the old sequence and does not cover Prod Testing.

## Proposed implementation

1. Add Prod Testing between Ready for Deploy and Prod Tested in canonical display order and the safe forward path. Continue discovering transition IDs from each issue's current API response; never hard-code transition IDs or assume metadata proves permission.
2. Align the frontend forward-move hint with this path. Give Prod Testing a stable, distinct badge color shared by the main table, filters, creation options, lookup results and workload. Align the versions-page badge for the same status.
3. Preserve current explicitly selected destinations, direct-transition preference, step-by-step read-back, stop-at-target behavior, partial-progress reporting and conflict handling. A requested Pending Verification destination remains Pending Verification. This compatibility fix does not change the meaning of a successful production test.
4. Extend stateful fake-Jira regression coverage for selecting Prod Testing, traversing it toward later destinations, stopping exactly there, denied/unavailable steps, accepted-but-unchanged responses, creation with the new target, and released-version orchestration through the shared transition service. Verify filters, inline/bulk options and saved views with the new status.
5. Update README compatibility notes: the deprecated monolith lacks the modern transition endpoint, and the old direct-to-Pending-Verification shell scripts do not share the app's forward-path logic. These historical helpers are not covered by the modern app fix; adapting their live bulk-mutation semantics requires separate scope. Do not execute them during validation.

## Proposed UI

Review `proposed-status-ui.html`. Illustrative data only. Keep the current table and existing Status controls. Place Prod Testing directly after Ready for Deploy and before Prod Tested. Apply a consistent teal-blue badge. Existing confirmation, loading, empty and error interactions remain; show the last verified status when a move stops. No additional subtitles or helper copy are proposed.

## Change scope

- UI-only: No.
- Backend changes: Yes, the Python Jira status order and forward-transition allowlist.
- Repositories: one, `/Users/mac/Desktop/folder/jira-management`, because it owns the local UI and transition orchestration. No other product repositories.
- Changed source files: `app/jira_client.py`, `app/templates/index.html`, `static/js/app.js`, `static/js/versions.js`; four relevant Python/JavaScript test files and README, nine files total.
- Database schema migrations: None.
- Data migrations/seeds: None.
- Database writes during investigation/verification: None. Jira investigation uses GET only; all write-path tests use mocks.
- Environment variables/configuration: None. No new owner or target-environment configuration is required.
- Deployment order: None. This is a local application update. No deployment or shared service restart is included.
- Implementation method: isolated worktree from freshly fetched origin/develop, preserve original checkout and intervening edits, then bring only the verified scoped changes into the local checkout after approval of this plan.
- Jira tickets proposed: 0. This local repository's existing task records document the project-specific instruction to skip Jira ticket creation. No live Jira mutation is proposed for this compatibility check.
- Commit/push/PR: not included in this proposal.

## Verification and limits

Run focused stateful fake-Jira tests, the existing Python suite, JavaScript tests/syntax checks, and a dedicated-window browser smoke test against mocked Jira. Record and clean up only task-owned fixtures and browser targets. Do not move live issues, assign anyone, change workflows, post messages or run the historical mutation scripts as a test.

Reads of YOBO-3953's transition menu timed out through the existing proxy. A subsequent read of another current Ready for Deploy issue, YOBO-3977, succeeded and confirmed its edge into Prod Testing. The next edge to Prod Tested is confirmed on YOBO-3941. No open workflow-placement decision remains for this scope. Jira metadata alone is not a workflow graph; permissions can still vary by issue and actor. No claim of live transition execution or production deployment is made.

## Approval request

Approve the scoped local app compatibility fix above. The supplied AGENTS.md requires a concrete implementation-plan approval before product code changes start. This plan is the reviewable scope for that gate.
