# Let issues move back through Blocked

Status: completed locally after the user's "please implement" approval. Seven verified files are applied to the original checkout. No live Jira writes, commits or pushes occurred.

## Completed result

Backward moves now prefer a direct transition; otherwise they reset once through Blocked and New as needed, advance through permitted steps, and stop at the selected destination. The reset preserves assignment. Denied/unavailable steps, conflicting edits, lost responses and unverifiable results stop further movement and retain verified progress. Existing forward and Prod Testing support remain intact.

174 pytest cases passed in the isolated worktree and again after applying the seven files to main; the suite includes 27 JavaScript behavior cases. JavaScript syntax and whitespace checks passed. Desktop and 390×844 Chrome viewport checks passed for cancellation and the complete backward path; the mobile partial-failure case stopped at New and displayed a visible error. Browser checks used native DOM scrolling, DOM clicks and select-widget changes; physical touch gestures and a physical device were not verified. Task-owned windows, server and named browser connection were cleaned up and their absence verified. See evidence.md and cleanup.json.

The scoped mobile work also constrains the status dropdown, confirmation and error feedback to the visual viewport, allows the filter header to scroll out of the way, and retains 44px nominal status/confirmation targets. This addresses the confirmed narrow-screen issues found during the planned mobile verification.

## User outcome

As the operator of the local Jira Management app, I want to return an issue to an earlier workflow status so its status reflects the work that still needs to happen. Selecting a destination should let the app execute the necessary existing Jira transitions one by one, including a reset through Blocked when needed, and stop at that destination.

## Confirmed evidence

- The supplied screenshot shows YOBO-2444 failing to move from Pending Verification to In Progress, with the app reporting that no safe forward transition path is available.
- A fresh read confirms YOBO-2444 is Pending Verification, assigned to lynn.li, and currently offers Blocked (191), Cancelled (211), Done (281) and New (321). No transition was executed.
- An existing Blocked issue, YOBO-3886, offers Unblocked (311) to New, plus Blocked and Cancelled. A New issue, YOBO-4014, offers Approve for Development (231) to Ready for Dev, plus Blocked and Cancelled.
- `app/jira_client.py` only invokes its reset helper for an explicit New destination. Other destinations use a strictly increasing rank in `DONE_FORWARD_PATH`. With Pending Verification ranked later than In Progress, the offered Blocked and New steps are discarded. The offline reproduction in `reproduce_current_behavior.py` returns the same error without making any POST request.
- Frontend guidance explicitly says forward moves never pass through New or Blocked. It needs to distinguish the new backward reset behavior.
- Current checkout is clean on main at 4bbd8fadbafb7ba52369f6565799f4419e4e4e2b. A fresh fetch confirms origin/develop at b2f0adec38dc07d20729bd08c34aea0007a1b1bd. Main includes the already completed Prod Testing compatibility fix, which must be preserved.

## Proposed implementation

1. Keep direct transitions first, including direct backward destinations.
2. For a destination earlier in the known workflow sequence with no direct transition, use the user-requested reset through Blocked. After reaching Blocked, refresh the menu and take the selected destination directly if available. Otherwise, move to New if permitted and advance through the known workflow sequence to the destination. If already Blocked, resume from its current menu instead of blocking again.
3. Bound the reset to one attempt; refresh available transitions and verify the actual issue status after every step. Use the returned transition IDs, not the observed IDs above as constants. Never use Cancelled or Done as intermediate reset shortcuts.
4. Preserve existing direct and forward behavior. A stalled forward move must not silently reset an issue through Blocked. Custom statuses without a known sequential route remain dependent on a direct Jira transition; do not invent paths or promise every status is universally reachable.
5. Preserve the assignee and other unrelated fields on the new reset path. Introduce no assignment writes. If developer pickup is unavailable without reassignment, stop at the last verified status and explain that Jira did not offer the next step. Leave the existing, separately authorized forward-pickup implementation outside this change.
6. Return the completed path and last verified status on partial failure. Stop on conflicts, denied/unavailable transitions, failed read-back, accepted-but-unchanged responses, or bounded-route exhaustion. Do not roll an issue backward again automatically after an error.
7. Apply the shared transition service to existing inline, detail and bulk status actions. Update the confirmation/hint to explain that a backward move can pass through Blocked and New. Keep the destination selection and one confirmation; do not add a separate user confirmation for every intermediate step.

## Proposed UI and mobile journey

Review `proposed-ui.html`: a standalone, interactive proposal with illustrative issue data and no Jira connection. Preserve the existing confirmation layout. Show the current and selected status and concise notice of the possible Blocked/New reset; avoid implying a complete path is known before Jira returns subsequent menus. The prototype's route is explicitly illustrative.

The actual mobile surface is responsive web, not a native app. Verify the affected journey at a narrow mobile viewport: reach the status column using the existing horizontally scrollable table or existing issue details, open the status selector by touch, search/select the destination, review the confirmation without horizontal clipping, and complete or cancel. Keep the modal body scrollable, actions reachable and comfortably tappable, and long status/error text wrapping. During movement, prevent duplicate submissions; on failure, retain the last verified status. No mobile table redesign or unrelated navigation change is included. Physical-device behavior is not yet verified and must not be claimed from browser emulation.

## Acceptance criteria

### Backward reset
Given Pending Verification offers Blocked but not In Progress, and subsequent menus permit Blocked, New, Ready for Dev, Assigned and In Progress in sequence, when the operator confirms In Progress, then the app executes those permitted steps in order and stops at In Progress with the original assignee preserved.

### Direct destination
Given Jira offers the selected destination directly, when the operator confirms the move, then the app uses the direct transition without a reset detour.

### Existing Blocked issue
Given an issue is already Blocked and Jira permits the route through New to the selected destination, when the operator confirms that destination, then the app resumes the route without repeating Blocked.

### Partial failure
Given a reset reaches New and Jira refuses or does not offer a required next step, when the app handles that response, then it stops and reports New and the completed path without claiming destination success.

### Conflicting edit or unverifiable result
Given a status move encounters a changed issue snapshot or cannot verify the result of a step, when that condition is detected, then no further transition or assignment change is attempted and the available verified progress is reported.

### Forward compatibility
Given a forward path or existing direct status action is supported, when it runs after this change, then it retains its current behavior, including Prod Testing support, with no added automatic reset for a stalled forward move.

### Mobile confirmation
Given the responsive-web page is used at a narrow mobile viewport, when the operator selects an earlier destination, then the selector, confirmation, cancel action and result remain usable without clipped dialog actions or hidden status/error text.

## Change scope

- UI-only: No.
- Backend changes: Yes, Python reset routing and verified progress/error handling in `app/jira_client.py`.
- Exact repository: one, `/Users/mac/Desktop/folder/jira-management`, which owns this local app's status service and UI.
- Expected files: `app/jira_client.py`, `static/js/app.js`, focused Python/JavaScript tests and README. `static/css/app.css` only for scoped confirmation/touch/wrapping corrections if the affected mobile journey requires them; template changes only if the existing confirmation cannot express the scoped behavior.
- Database schema migrations: None.
- Data migrations/seeds: None.
- Live database writes/investigation: None.
- New/changed environment variables and configuration: None; no environment owner or rollout needed.
- Deployment order: None. Local application update only.
- Approval status: Approved and completed locally. Application changes are unstaged and uncommitted in the original checkout.

## Execution and verification

After approval, refresh develop again and create an isolated task branch/worktree from origin/develop under `/private/tmp/jira-management-backward-status-moves-20261106`. Explicitly carry the current committed application baseline at 4bbd8fa into that isolated workspace so the existing Prod Testing fix is retained. Record that baseline separately and review the new change only against it. After tests, copy only this task's changed files back to the original checkout after verifying no intervening edits. Preserve main, its index, other branches and unrelated work.

No commit, push, PR, merge, develop-branch write, deployment, shared server restart, Slack send or live Jira mutation is included. Do not move YOBO-2444 as a test; it is evidence for the requested app behavior, not authorization to reopen or edit that issue. Keep the existing repository-specific no-ticket exception: exact proposed Jira ticket count is 0.

Run focused stateful fake-Jira regression tests for backward/direct/already-Blocked paths, stopping at selected targets, missing menus, permissions, failed read-back, unchanged responses, conflicts and bulk partial results. Run the existing relevant suite and JavaScript syntax/behavior checks. Perform mocked browser checks of the actual app on desktop and a mobile viewport. Record owned process/window/target identities, preserve evidence, and close/stop only verified task-owned test resources afterward.

## Remaining limits

The post-reset menu for YOBO-2444 cannot be observed without moving that live issue. Representative menus establish the initial reset edges, and stateful tests verify the forward stages. The implementation checks permissions and available transitions at runtime and cannot guarantee that Jira permits the entire route for every issue. No live issue was moved. Physical-device/touch behavior remains unverified; the Chrome viewport checks exercise the actual responsive-web handlers and states. No implementation approval or product decision remains open for this scope.
