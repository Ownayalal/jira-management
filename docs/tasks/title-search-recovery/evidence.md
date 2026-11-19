# Title-search recovery — completed locally

The reported query now recovers YOBO-4065 under a clearly labelled Similar titles notice when strict search finds no results. Six verified files are applied to the original checkout. Prior Prod Testing and backward-status changes are preserved; the original branch and index were not changed. Changes remain uncommitted and unpushed.

## Scope delivered

One repository: `/Users/mac/Desktop/folder/jira-management`, owner of the local search UI and Jira read path. UI-only: No. Backend: Yes, strict-first search orchestration, bounded candidate retrieval and lexical ranking. Database schema migrations, data migrations/seeds, live database changes, environment/configuration changes: None. Deployment order: None; local source update. No live Jira writes or external messages occurred. Jira tickets created/reused: 0, under the approved repository-specific local-app exception.

## Acceptance evidence

| Check | Verified result |
| --- | --- |
| Original query | Before the fix, live read-only reproduction returned zero for `WhatsApp agent cannot save content plans to Marketing Calendar`. `WhatsApp Calendar` returned YOBO-4065, `Saving WhatsApp content plans to Marketing Calendar requires manual entry`, In Progress. The new regression and actual app browser checks recover that key/title/status from representative offline Jira responses. |
| Strict results first | Unit regression verifies existing results and ordering without a fallback read. |
| Filters | Complete generated text expression is replaced; supported filter clauses are validated and copied verbatim, including quoted/parenthesized component names. Browser checks exclude the candidate when another assignee is selected. |
| IDs, views and manual JQL | Exact-key and numeric-only inputs never trigger recovery. Manual JQL without an explicit search parameter remains literal. Existing saved-view/ID tests pass; browser checks preserve exact-key lookup. Existing saved-view handling retains the search parameter. |
| Ranking | At least two distinct significant words and at least half of the query words must overlap. Title similarity orders qualifying candidates; description-dependent matches rank later. Tests reject generic single-word overlap and deduplicate results. |
| Description opt-in | Unit regressions verify descriptions are fetched/considered only for the matching opted-in generated query. |
| Bounds and errors | One fallback read, at most 200 candidates, with the actual inspected count disclosed when incomplete. Service failures show retry rather than successful empty results. Browser checks verify empty results, errors and successful retry. |
| Desktop/mobile | Actual Enter/button handlers, relevant result rendering, issue details, filter changes, exact keys and retry pass at 1280×900 and 390×844. Native DOM scrolling verifies the mobile title/retry button can be fully brought into view. No runtime JavaScript errors captured. |

Recovery is lexical, not unrestricted semantic or synonym search. It requires an explicit search parameter and an exactly recognized generated query structure, with 2–24 distinct significant terms and at most 2,048 raw characters. Unsupported/manual queries stay literal. A truncated candidate set can omit older matches and is disclosed.

## Checks run

- Full pytest suite: **209 passed**, in the isolated worktree and again after applying the files to the original checkout. Includes 35 new search cases and the existing 27 JavaScript behavior cases.
- JavaScript syntax and `git diff --check`: passed.
- Final browser-results.json: all eight desktop/mobile scenarios passed. Screenshots include desktop-similar-titles.png, mobile-result-title.png and mobile-search-error.png.
- Browser fixture blocks external HTTP and rejects mutation requests. No live issue or worklog was changed for testing. Physical-device touch, mobile OS keyboard and assistive technology remain unverified.

Native-scroll verification exposed Chrome expanding its layout viewport for the wide table while the recovery result remained below the visual viewport. Scoped mobile CSS bounds the recovery page's body scroll area to the visual viewport. Native scroll/read-back then passed. Earlier failed browser runs/screenshots remain historical evidence; final results supersede them.

## Delivery identity

Fresh origin/develop: `b2f0adec38dc07d20729bd08c34aea0007a1b1bd`. Original HEAD: `4bbd8fadbafb7ba52369f6565799f4419e4e4e2b`. Local branch: `fix/title-search-recovery-20261111`; worktree: `/private/tmp/jira-management-title-search-recovery-20261111`. Approved current application baseline, including earlier completed local fixes, was carried into the worktree and recorded in baseline.json.

Applied files: README.md, app/search.py, app/rendering.py, app/templates/index.html, static/css/app.css and tests/test_search_recovery.py. The guarded apply checked every seeded original file against its recorded hash before writing, then copied only these six files. applied-files.json records resulting hashes/index preservation; task-diff.patch contains this task's delta against the preserved application baseline.

## Cleanup

All recorded task-created Chrome targets were closed and absence checked, including final target `96CC673536CE5529DFC37BF3C5E41C9B`, window `1936328590`. Fixture PID 45193 and named connection PID 41173 exited; process absence and port 18767 release verified. Earlier owned fixtures were stopped through their verified PTYs before replacement. Browser ownership history retains prior exact targets/closure results.

User Chrome, existing app servers, shared browser daemons, monitors and CMUX sessions were preserved. Isolated worktree/evidence retained for review. No pending approval or implementation work remains for this scope.
