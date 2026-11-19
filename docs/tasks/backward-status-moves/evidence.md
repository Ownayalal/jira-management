# Backward status moves: implementation evidence

Completed locally in jira-management on 2026-11-06. Seven files were applied to the original main checkout after checking for intervening changes; the complete manifest is in applied-files.json. No live Jira issue was moved and no commit or push occurred.

## Behavior verified

- Direct destinations win. Otherwise an earlier known destination resets through Blocked, then New if needed, and follows existing permitted forward steps to the selected target. An already-Blocked issue resumes without blocking again, and a destination offered immediately after Blocked skips New.
- Every step refreshes available transitions and verifies actual status. Reset routing is bounded to one attempt and never uses Cancelled or Done as a reset shortcut. Ordinary forward moves do not automatically reset on failure.
- The new reset path never changes assignment. It stops if pickup is not offered with the existing owner. Conflicting edits, unavailable/denied steps, failed read-back and accepted-but-unchanged responses stop further movement; verified progress is retained. A lost response is read back without automatic retry.
- Existing Prod Testing ordering/path support is preserved.

## Validation

The first stateful regression run reproduced 20 failures before implementation. Final worktree and original-checkout pytest runs passed 174 cases, including the 27-case JavaScript behavior suite. `node --check static/js/app.js` and `git diff --check` passed. A pre-existing urllib3/LibreSSL warning remains.

Browser results are in browser-results.json. The actual FastAPI app ran with mocked Jira; external HTTP and database access were disabled in the fixture. Desktop and 390×844 mobile Chrome viewport checks verified cancellation performs no transitions, then verified the full Pending Verification -> Blocked -> New -> Ready for Dev -> Assigned -> In Progress path and preserved owner. A mobile failure scenario stopped at New, updated the row to New and showed an error within the visible viewport. There were no JavaScript runtime errors.

Browser interaction used native DOM scroll, DOM clicks and select-widget changes to avoid unreliable native input in background windows. This verifies responsive layout and application behavior in Chrome emulation; it does not verify physical touch gestures, a physical phone or Safari. Screenshots: desktop-confirmation.png, mobile-confirmation.png, mobile-partial-failure.png.

Mobile checks exposed layout/visual viewport differences. The status dropdown now fits the visual viewport; the confirmation and toast use its size/offset. The affected narrow-screen page can scroll vertically, the table keeps horizontal scrolling, long result text wraps, and status/confirmation controls have nominal 44px targets.

## Repository and scope

- Original application baseline: 4bbd8fadbafb7ba52369f6565799f4419e4e4e2b on main.
- Fresh develop/worktree base: b2f0adec38dc07d20729bd08c34aea0007a1b1bd. The approved current application baseline was carried into the isolated worktree before new edits; baseline.json records that step.
- Worktree: /private/tmp/jira-management-backward-status-moves-20261106; branch fix/backward-status-moves-20261106. It is retained with uncommitted changes; no task commit, remote branch or PR was created.
- Seven changed files: README.md, app/jira_client.py, static/css/app.css, static/js/app.js, tests/saved_views.test.cjs, tests/test_smoke.py and new tests/test_backward_status_moves.py. No customer chat messages, AI prompts or configuration seeds were added.
- Change scope completed: UI-only No; backend Yes; one repo jira-management for status routing/UI. Database migrations, seeds, live database writes, environment/config changes and deployment order: None.
- Jira tickets proposed/created: 0, following the approved local-repository exception.

## Cleanup and limits

The task-owned server and named browser connection exited, both PIDs were verified absent, port 18766 was released, and exact task-owned targets were closed. See cleanup.json and browser ownership/history. User tabs, shared services, local app servers and CMUX sessions were preserved.

Jira permissions and subsequent workflow menus still vary per issue. The live screenshot issue was read only; runtime checks decide whether its complete route is permitted. Application code compliance and mocked checks are not proof of a live Jira transition or deployment.
