Account-specific pickup and conflict handling implemented after latest user instruction; 110 tests and mock browser verification passed. See task-brief.md for current scope, limits and verification. Historical plan below is superseded. No tickets or Jira workflow edits.

# Move Jira issues step by step to the selected status

Status: local code fix implemented following Lynn's explicit override: no Jira tickets or Jira writes. Historical proposal below is superseded. No stage, commit or push. Unrelated local changes preserved.

Verification: 93 tests passed; JavaScript syntax and whitespace checks passed. Mock HTTP API reached Ready for Deploy through every available intermediate step. The local app responds after automatic reload. Live YOBO-3695 movement remains unverified because Jira exposes only Blocked and Cancelled.

## Problem and evidence

The local Jira Management app lets Lynn select a later workflow status and attempts to walk through intermediate statuses. Its backend DONE_FORWARD_PATH and frontend hint omit Ready for Dev. A menu offering only Ready for Dev cannot advance toward Assigned or a later target. This is a confirmed code defect.

Separately, live read-only checks for YOBO-3695, currently Ready for Dev, returned only Blocked and Cancelled through both Lynn's configured PAT and her Chrome Jira session. General TRANSITION_ISSUES and ASSIGN_ISSUES permissions are true. Stanley moved Ready for Dev to Assigned on 12 October. The exact transition conditions cannot be confirmed: workflow administration API returned 401. A code change must not be presented as guaranteed to restore that unavailable transition.

## Requested behavior

The user selects the destination, including Ready for Code Review, Ready for Deploy, Pending Verification, Prod Tested or Done. The app uses Jira's existing transition API one step at a time, refreshing the transition menu and actual status after each move, until it reaches that exact destination. This is a general destination-selection fix; Ready for Dev is only one intermediate step. No Jira workflow edits are requested or proposed. Existing code already attempts this for known forward statuses; the implementation must correct that behavior rather than claim the entire mechanism is new.

## Proposed solution and acceptance criteria

1. Support API moves through the complete forward sequence to the exact selected destination: New -> Ready for Dev -> Assigned -> In Progress -> Ready for Code Review -> Ready for Test -> Under Testing -> Ready for Deploy -> Pending Verification -> Prod Tested -> Done. Stop at the selected destination. Add Ready for Dev as an intermediate step and align UI hints with the behavior. Use actual Jira target names and transition IDs returned by the API; do not assume a new name such as Waiting for Code Review exists.
2. Keep direct transitions first. Re-fetch available transitions after intermediate moves and verify actual issue status after each successful transition response. Report the verified current status and any partial progress accurately.
3. When no forward transition exists, report that Jira returned no next step, include available transitions, and distinguish this from a failed transition request. Preserve the issue rather than introducing a Blocked/Cancelled detour for forward moves.
4. Preserve assignment, release, component and other unrelated fields.
5. Cover complete chains ending at Ready for Code Review, Ready for Deploy and Prod Tested, stopping at the selected target, direct moves, the new intermediate step, a response that succeeds without changing status, and unavailable/partial paths in offline regression tests. Run the applicable existing test suite and browser smoke checks against a mocked local server; do not move live product issues as a test without separate authorization.

## Change scope

- UI-only: No. The app's Python server chooses and executes Jira transitions.
- Backend changes: Yes, Jira transition routing and result verification in app/jira_client.py; API changes only if needed to expose accurate results.
- Database changes required: No. No schema, migration, backfill or database write. Read-only Jira investigation only so far; implemented user-triggered status changes write Jira using its existing transition endpoint.
- Repositories to change: one, /Users/mac/Desktop/folder/jira-management. Update app/jira_client.py, static/js/app.js and relevant tests. No Superhost/product repository change.
- Approval status: Proposed. No implementation completed.

## Jira proposal

Exact proposed new ticket count: 1.

- Title: Move Jira issues step by step to the selected status
- Type: Bug
- Priority: Medium
- Project: YOBO
- Component: Others (10801), validated against project metadata.
- Fix version: unset, proposed because this is local Jira tooling rather than a product release. Requires approval of this choice; no release has been silently selected.
- Assignee: lynn.li, display name lynn.li; confirmed assignable. This assignment is proposed under the opt-in delivery workflow.
- Description: Users should select a destination such as Ready for Code Review, Ready for Deploy or Prod Tested, and the Jira Management app should execute existing API transitions step by step until it reaches that exact destination. Correct the existing forward-path behavior to handle the complete sequence, including the new Ready for Dev intermediate step; refresh transitions and verify status after each move; stop at the selected target and show accurate partial failures. No Jira workflow edits or unrelated field changes. Acceptance criteria are the five items above. The exact Ready for Dev -> Assigned availability for YOBO-3695 remains a separate unresolved workflow check.
- Duplicate search: YOBO and read-only YMS searched for Jira transition, Jira status, Ready for Dev and Jira management. One unrelated result (YMS-333, business creation agent behavior); no likely duplicate found. Repeat before creation.

## Base, isolation and testing

Fresh origin/main was fetched successfully and inspected at 031a51e823f0d67f49e1ae39a47b225aac456a56; the omission is present in that code. Follow-up remote branch listing confirmed main exists and develop does not. Request an explicit exception to use latest origin/main. Fetch again before branching.

Preserve current checkout and its unrelated modified app/jira_client.py and tests/test_smoke.py (fuzzy summary lookup changes). Do not include them in this fix.

After approval, create a new task-owned branch fix/<actual-Jira-key>-ready-for-dev-status-moves and isolated worktree docs/tasks/jira-status-moves/implementation from the approved fresh remote base. Commit and push only that branch to origin (Ownayalal/jira-management). No merge, deployment, existing server restart, Slack sharing or unrelated Jira issue transitions.

Approval covers the scoped new Bug, assignment, evidence/development comments, isolated worktree and branch, implementation, relevant tests, staging, commit and branch push. The main-base exception and unset fix-version choice must be explicitly approved. A fresh base remains a prerequisite even after approval.
