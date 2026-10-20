# Saved-view filters fix

Lynn requested fixing saved views after “Ready for Dev and Unassigned” returned New tickets. She explicitly authorized updating develop directly for jira-management only, without the Jira ticket workflow or another conversational approval gate. Earlier project instructions waived browser testing.

## Completed change scope

UI-only: Yes. Backend changes: No. Database changes: No. One repository: jira-management. Existing browser localStorage remains in use; optional limit/search fields are backward-compatible with saved entries containing only name and JQL. No database configuration rows, schema changes, migrations, Cadra setup, Jira writes or other repositories are involved.

## Evidence and cause

Inspected and fetched origin/develop at 491a21f859f0fbe5bc32deb7b46707b13a51fb10. Original checkout had the earlier authorized feature files applied locally on main; they were preserved. Implemented in /private/tmp/jira-management-saved-views-20261020 on fix/saved-views-20261020.

Baseline code reproduced two failures: saveView read the hidden JQL input while status filtering was client-side, so a selected Ready for Dev status was omitted; initOpenOnly could rebuild a saved history query from dropdowns when remembered open-only was enabled, discarding its history/date predicate. Multiword status/type/component values in generated IN clauses also lacked quoting.

The fix captures the executed query plus effective status/open-only filtering, local text search and result limit. Loading a view preserves its query and avoids startup navigation. Saved-query previews, active view styling, explicit same-name updates and storage error handling make the result reviewable. No missing historical filter is inferred from a view's name. Existing incomplete entries require one explicit update with the intended filters.

Interactive browser verification was not performed, following Lynn's project waiver. Verification completed: 131 pytest tests passed, including a wrapper that runs 16 focused Node saved-view behavior tests; JavaScript syntax and git diff checks passed. Original failures were reproduced against the pre-change Git source. Tests use no live Jira mutations. No customer chat messages or AI prompts were introduced; new copy is internal Jira UI feedback. No PR was created.

One logical commit: f00c67f, “fix: preserve complete saved-view filters”. Target remote: https://github.com/Ownayalal/jira-management/tree/develop. The five verified source/test files were also copied into the original checkout after checking for intervening edits. Original branch, index, other files and saved browser data remain untouched. No app restart is needed for these static JS/CSS changes; refresh the page.

UI proposal: proposed-saved-view-ui.html. Jira ticket count: 0, following the explicit project exception. Push succeeded: origin develop advanced from 491a21f to f00c67f. The isolated implementation worktree is clean.

## Follow-up: old malformed queries

Lynn's subsequent screenshot showed Jira rejecting the reserved word `for` in a legacy query containing `status in (Ready for Dev)`. A read-only Jira search reproduced HTTP 400 for that syntax; the quoted form returned 60 unassigned Ready for Dev tickets. The JavaScript served on localhost:8765 matched f00c67f, so the initial fix was present on the server but did not repair already malformed query strings.

Follow-up commit b2f0ade, `fix: repair legacy unquoted saved statuses`, pushed directly to develop under the existing project authorization. It repairs only fully recognized unquoted status IN/NOT IN lists outside string literals. Existing saved links and current URLs are normalized; quoted, unknown, mixed or incomplete lists remain untouched. Other URL parameters and browser data are preserved. Repair is idempotent and has regression coverage for redirect loops and quoted search text.

Verification: 131 pytest tests passed, now including 22 focused Node saved-view checks; JavaScript syntax and diff checks passed. Read-only Jira validation succeeded; no Jira mutations or browser interaction occurred. The two changed files were copied locally after confirming they still matched the preceding commit. Local app JavaScript was fetched again to verify the repair is being served. Refresh the page (hard-refresh if necessary) and reopen the existing view. This repairs missing quotes only; genuinely omitted historical filters still require an explicit update.

Completed change scope remains UI-only Yes; backend No; database No; jira-management only. No Jira tickets. History was not rewritten: f00c67f and b2f0ade are separate published commits for the original fix and its follow-up.
