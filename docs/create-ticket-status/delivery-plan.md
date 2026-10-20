# Add status selection to Create Ticket

Status: proposed; source code unchanged. Lynn requested the feature and said to proceed. Her earlier project-wide instruction explicitly skips Jira ticket creation. This plan makes the implementation scope concrete for the product-delivery approval gate.

## Outcome and evidence

Lynn creates tickets in the local Jira management app and sometimes needs a completed requirement to start in Ready for Dev. The current dialog has no Status field. `submitNew()` sends no status, and `do_create_issue()` returns immediately after Jira creates the issue in its initial workflow status. The existing `do_transition()` handles permitted workflow steps and verifies results. No Jira workflow change is needed.

The original working tree was clean. `origin/main` is `01734dc622b342fe24338a5b3fb1e1ef14c68a20`; a fresh remote heads query confirmed the same SHA. The remote has no develop branch. A broad fetch failed with an empty server reply; the subsequent explicit `git fetch origin main` succeeded. Refresh main again before creating the implementation worktree. Live Jira permissions and type-specific status availability have not been verified in this task.

## Proposed UI and behavior

Reviewable interactive proposal: `../create-ticket-status-proposal.html`. It preserves the current dialog’s visual language. All sample ticket data and status choices are illustrative.

1. Put Status beside Type, with New / Jira default selected initially; put Fix version below them. Load status options for the selected issue type from Jira project metadata. Preserve an existing target only if valid for the new type; otherwise reset to the default and explain the reset. Disable custom targets while metadata loads or fails. Default-status creation remains available. Provide retry for metadata errors.
2. Choosing Ready for Dev reveals a required confirmation that the user reviewed the description and acceptance criteria and resolved all open requirements and decisions. Do not infer readiness from status selection. If requirements remain open, create in New instead. Validate confirmation server-side before creating. The app cannot independently adjudicate ambiguous requirements; the explicit review remains Lynn’s responsibility.
3. Create the issue once using the existing API, then use the existing transition service for the selected target. Do not set Jira’s status field directly or change workflow configuration. Retain existing assignment preservation and concurrent-edit checks.
4. Display progress during creation and status movement; prevent repeat submits. Keep attachments and native issue links working. Show verified final status on success.
5. If creation succeeds but status movement fails, return the created issue key and last verified status, or explicitly mark it unverified. Show a partial-success message and access to the existing issue. Never present this as a failed creation that invites another create. Preserve the key across recoverable errors.
6. A recovered creation timeout must follow the same status finalization path. If creation is uncertain and cannot be reconciled, preserve the existing warning to search before retrying.
7. Metadata availability does not prove a transition is permitted. Respect Jira’s available transitions and report permission or workflow restrictions accurately.

## Change scope

- UI-only: No. This includes server-side create finalization and validation.
- Backend changes: Yes. Type-specific status metadata, target validation, post-create transition handling and partial-success responses.
- Database changes required: No. No schema, migration, backfill, or live database write is planned. Existing local audit logging remains in use.
- Repositories to change: One, `jira-management`, for its existing dialog, JavaScript, FastAPI/Jira client and relevant tests.
- Approval status: Proposed. No product source has been edited.
- Jira tickets: 0, following Lynn’s earlier explicit exception for this local project. No live issue creation, transitions, reassignment or workflow changes during verification.

## Proposed execution

Approve `origin/main` as the base because this repository has no develop branch. After a successful fetch, create an isolated worktree under `/private/tmp/jira-management-create-ticket-status-20261016`, branch `feat/create-ticket-status-20261016`. Implement and test there, preserving the original checkout. After tests, bring only this feature’s reviewed source changes into the local checkout so the local app can use them, checking for intervening edits first. This plan requests approval for that explicit local source update. Do not stage, commit, push, open a PR, merge, deploy, change Jira data, or restart a live process under this plan.

Expected files: `app/templates/index.html`, `static/js/app.js`, `static/css/app.css` only if required for the status/readiness/error layout, `app/routes/api.py`, `app/jira_client.py`, and relevant tests. Adjust rendering only if necessary to expose metadata without an additional request.

## Acceptance criteria and verification

- New/default and Ready for Dev creation both work in mocked integration tests; custom status options reflect the selected issue type.
- Missing readiness confirmation and invalid targets fail before any create request.
- Partial transition failure, permission denial, successful response without status change, metadata failure and timeout recovery preserve correct created-key and status semantics.
- Existing links and attachments continue after a successful creation even if a status move fails; created-ticket feedback reports all partial failures.
- Default creation remains backward-compatible for callers omitting status.
- Run the repository’s offline pytest suite and JavaScript syntax checks. Add focused behavior tests for the API orchestration and failure paths.
- Use a fresh dedicated Chrome window, explicitly identify it, and run browser smoke tests against an isolated mocked Jira server. Verify loading, type changes, New, Ready for Dev review validation, success, permission/error feedback and repeat-submit prevention. Do not reuse Lynn’s Chrome windows or perform live Jira writes.

## Decision needed

Approve the concrete UI/backend scope and the `origin/main` base exception, isolated implementation worktree, tests, and final local source update. No ticket, commit, push or live Jira action is included.

## Completed delivery

Lynn approved this plan, then explicitly authorized committing and pushing directly to develop for this repository only and waived browser testing. Created remote develop because it did not exist. Commit: 491a21f, `feat: choose status when creating tickets`. Remote: https://github.com/Ownayalal/jira-management/tree/develop.

Change scope completed: UI-only No; backend Yes; database changes No; one repo, jira-management. Six source/test files changed. 130 pytest tests passed; JavaScript syntax and diff checks passed. Browser smoke tests were explicitly skipped at Lynn’s request. No live Jira writes, workflow changes, PRs or live process restarts occurred. Customer-copy ownership check: the diff introduces internal Jira management form/status feedback only; no customer chat messages or AI prompts.

The same six tested files were copied to the original checkout after checking for intervening edits. Original main branch and index remain unchanged. The local server may need a restart to load backend changes; this task did not restart it.
