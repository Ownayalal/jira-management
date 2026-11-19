# Recover relevant tickets when title wording differs

Status: Completed locally after the user's `please proceed` approval. Six verified files are applied to the original checkout. No external records changed; no commit or push occurred. See evidence.md. The proposed design below records the approved plan.

## Problem and evidence

The main ticket search returns no results for `WhatsApp agent cannot save content plans to Marketing Calendar`. A read-only request reproducing the generated JQL returned total 0. Searching `WhatsApp Calendar` returned YOBO-4065, whose current title is `Saving WhatsApp content plans to Marketing Calendar requires manual entry`, status In Progress. This is a local-app search defect; YOBO-4065 is evidence, not the issue to edit.

`static/js/app.js` builds an AND of significant wildcard tokens and alternative whole-query clauses. Jira Data Center combines adjacent text terms with AND, so the alternatives still require the entered wording. The UI offers no similar-title recovery. Atlassian documents this text-query behavior: https://confluence.atlassian.com/jirasoftwareserver/search-syntax-for-text-fields-939938747.html . This documented syntax supports the diagnosis; the proposed fallback and ranking are local product choices, not Atlassian requirements.

Current main baseline: 4bbd8fadbafb7ba52369f6565799f4419e4e4e2b. Fresh fetch succeeded; origin/develop: b2f0adec38dc07d20729bd08c34aea0007a1b1bd. Current source also contains the completed, uncommitted backward-status-move fix. Preserve it.

## Proposed behavior

1. Keep the existing strict search first. When it returns tickets, preserve its results and ordering.
2. Only when a recognized, app-generated multiword text search returns zero tickets, make one bounded fallback read using alternative significant terms. Preserve every project, status, assignee, component, type and version constraint. Recognize and replace only the complete generated search expression; never strip arbitrary JQL using broad regex substitutions. Unsupported/manual JQL remains literal.
3. Rank the candidate titles by meaningful word overlap and normalized title similarity. Require at least two significant overlapping terms and at least half of the distinct query terms; ignore common connective words. Do not treat one generic word as sufficient. Retrieve at most 200 candidates and clearly disclose truncation if Jira reports more. This is lexical recovery, not unrestricted semantic or synonym search.
4. Present recovered rows in the existing ticket table under a concise `Similar titles` notice. Show `No full-word matches. Showing similar titles.` so operators can distinguish approximate results. Keep the entered search text and filters visible. Do not automatically select a ticket or run any edit.
5. Respect the existing include-description opt-in. With it off, recovery uses titles only; with it on, matching may use descriptions as well, with title matches preferred. Fetch description data only when required for that opted-in path.
6. Preserve exact issue-key lookup, numeric-ID behavior, saved views, manual JQL and normal short searches. Do not apply automatic recovery to an explicit key search. Retain search context through normal filter changes and reloads.
7. Distinguish no relevant matches from Jira failure. Show a retryable search error on failed reads; never present a service error as a successful empty collection. Bound fallback to one attempt; no automatic retry loop.

## Proposed UI and journey

See proposed-ui.html, a static illustrative preview with desktop/mobile layouts and switchable result, empty and error states. It has no Jira connection. Keep the existing main search field and Search button. The notice sits immediately above the existing result table. The recovered title remains readable, with key and current status visible. The final implementation reuses existing styling/table interactions rather than redesigning the app.

Responsive-web journey: enter or paste text, submit by Enter or Search, see loading feedback, read the similar-title notice and result, then use the existing issue link/details. At narrow widths the search control, notice and recovery actions wrap; long text remains readable and the existing table scrolls horizontally. Verify keyboard focus and mobile viewport behavior. Physical-device touch/keyboard behavior must remain explicitly unverified unless actually tested.

## Acceptance criteria

- Given the reported query and the verified current YOBO-4065 title, when strict search has zero results, then the recovered results include YOBO-4065 with its current title and status, labelled as similar titles.
- Given strict search already finds tickets, when the search runs, then no fallback read occurs and current ordering is preserved.
- Given active filters exclude a candidate, when fallback runs, then that candidate remains excluded.
- Given an exact key, numeric key shortcut, saved view or manually edited unsupported JQL, when it is opened or submitted, then existing lookup/query behavior remains intact.
- Given only unrelated candidates or a single generic shared term, when recovery ranks candidates, then it does not present those as relevant matches.
- Given include description is off, when recovery runs, then descriptions do not influence results; enabling it explicitly permits description matching.
- Given a Jira failure or candidate cap, when results render, then the UI distinguishes failure or incompleteness from a complete zero-result search and provides an appropriate next action.
- Given desktop or narrow responsive-web use, when searching and opening a result, then the search, notice and recovery controls remain reachable and usable by keyboard and within the viewport.

## Change scope

- UI-only: No; server-side bounded candidate retrieval/ranking and rendering change.
- Backend changes: Yes, main-page search orchestration and read-only Jira search helpers. No Jira mutation behavior changes.
- Repositories to change: One, `/Users/mac/Desktop/folder/jira-management`, owner of this search UI and Jira read path.
- Expected files: `app/rendering.py`, `app/jira_client.py`, `app/routes/views.py` if explicit search context is needed, `static/js/app.js`, `app/templates/index.html`, scoped `static/css/app.css`, focused tests and README. A small dedicated search helper module is allowed if it keeps query validation/ranking isolated.
- Database schema migrations: None. Data migrations/seeds: None. Live database reads/writes: None.
- Environment/configuration changes: None. No credentials, indexing configuration, new dependencies or AI service required.
- Deployment order: None; local source update only.
- Approval status: Approved and completed locally. Fallback, ranking constraints and scoped mobile scroll correction are implemented and verified. No database, environment or additional-repository scope was added.

## Execution boundary

After approval, refresh develop and create `/private/tmp/jira-management-title-search-recovery-20261111` on a new local `fix/title-search-recovery-20261111` branch from origin/develop. Carry the current application baseline into that isolated workspace, including the already completed Prod Testing and backward-status fixes. This carry-forward explicitly includes the current modified README.md, app/jira_client.py, static/css/app.css, static/js/app.js, tests/saved_views.test.cjs, tests/test_smoke.py and new tests/test_backward_status_moves.py, plus committed application files needed to retain the current app baseline. Record hashes and keep the new task diff separate.

After verification, apply only this task's source/test/documentation delta to the original checkout after checking no intervening edits. Preserve its branch, index, unrelated edits and all existing task artifacts. No staging, commit, push, PR, merge, deployment, shared-service restart, live Jira mutation or external message is included.

Exact proposed Jira ticket count: 0, retaining the repository-specific local-app no-ticket exception documented in the approved backward-status and compatibility task plans. No issue metadata, assignment, version or transition is proposed. In particular, do not edit or move YOBO-4065.

## Verification

Add meaningful regression coverage for the original query, strict-first behavior, overlap/ranking, unrelated results, preserved filters, query escaping, exact IDs, unsupported/manual JQL, description opt-in, errors and bounded candidate retrieval. Run the relevant existing Python and JavaScript tests, syntax and whitespace checks. Browser-test the actual app against a task-owned mocked Jira fixture on desktop and mobile viewport; exercise results, empty/error recovery, filters and issue navigation without live mutations. Record exact process/window/target ownership, preserve evidence and clean only verified task-owned resources.
