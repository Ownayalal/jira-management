# Compact fix-version column — completed locally

The main ticket table now has a 200px fix-version column. Long and multiple version names wrap across lines without ellipsis or clipping; unbroken names can break only where needed. The existing edit control stays176px wide. The two-file delta is applied locally and remains uncommitted/unpushed.

## Confirmed cause and change

The previous cell rule used `white-space:nowrap`, and its Tom Select wrapper had no column-specific width bound. In the actual app with offline representative data, one unbroken name made every fix-version cell776.15625px wide and the edit control754.15625px wide; all names stayed on one line. The browser regression failed on this expected width assertion before any product change.

The fix constrains only fix-version header/cells to200px, the displayed value/edit control to176px and enables normal whitespace plus `overflow-wrap:anywhere` for full version text. A semantic `fixv` class marks the header. Header text remains exact, preserving the saved column-order key; class selectors follow reordered columns. No rendering data, Jira options, APIs or edit behavior changed.

## Verification

| Actual app browser check | Desktop1556×950 | Mobile390×844 |
| --- | --- | --- |
| Cell/control width | 200px /176px | 200px /176px |
| Short version | One line | One line |
| Long spaced name | Three lines, full text | Three lines, full text |
| Multiple versions | Two lines, full text | Two lines, full text |
| Long unbroken identifier | Five lines, no overflow | Five lines, no overflow |
| No fix version | Em dash preserved | Em dash preserved |
| Column reordering | Pass | Pass |
| Tom Select open/cancel | Pass; dropdown within viewport | Pass; dropdown within viewport |
| Native-select fallback,301 rows | Pass; compact and wrapped | Pass; compact and wrapped |
| Runtime errors/mutation requests | None | None |

Browser evidence: browser-results.json and screenshots desktop-column.png/mobile-column.png. These use the actual app against a task-owned offline fixture, which blocks external HTTP and rejects mutation requests. Mobile is Chrome viewport emulation, not a physical device; physical touch, OS keyboard and assistive technology remain unverified. Existing horizontal table scrolling is retained. Measurements establish wrap/overflow behavior even for mobile rows outside the initial screenshot.

Full existing suite: **209 passed** at baseline, after the source change in the worktree and after applying the two files locally. The existing urllib3/LibreSSL compatibility warning remains unrelated to this CSS change. Whitespace check passed. No implementation-mirroring CSS tests were added; the browser regression asserts rendered widths, line heights, overflow and control behavior instead.

Independent scoped source review found no defects. It confirmed header/saved-order identity, selector specificity, fit of content+padding in the200px cell, complete wrapped names and unchanged body-parented dropdown sizing.

## Change scope and source identity

UI-only: Yes. Backend changes: None. Database schema migrations/data migrations/seeds/live database writes: None. Environment/configuration changes: None. Deployment order: None. One repository, jira-management, owner of the local table/styles. Applied source files: static/css/app.css and app/templates/index.html. Jira tickets:0, under the approved local-app exception. No live Jira write, external message, service restart, commit or push occurred.

Freshly fetched develop: b2f0adec38dc07d20729bd08c34aea0007a1b1bd. Preserved original HEAD:5992bd1e89768b1f97e7d60f242375e1995ed683. Isolated branch:fix/compact-fix-version-20261130; worktree:/private/tmp/jira-management-compact-fix-version-20261130. The approved current committed app baseline was carried forward and recorded in baseline.json. All36 seeded original files were checked for intervening edits before applying only the two scoped files; Git index hash was preserved. Final source delta:4 insertions,2 deletions. See applied-files.json and task-diff.patch.

## Cleanup

Both exact task-created targets closed and absence verified: E2A969A12DB55F9C73D3E727E0CB82F8/window1936332752 (red regression) and5CE5FF7068665984557A9B999DF79213/window1936332755 (green verification). Owned fixture PID44803 (start30Nov12:26:38SGT) stopped through its exact PTY; named jirafixcol1130 connection PID44856 (start12:26:43SGT) stopped after target closure. `ps` returned neither PID and `lsof` returned no listener on18768 after cleanup. User Chrome, existing app servers, shared daemons, monitors and CMUX sessions preserved. Worktree/evidence retained. No required work or approval remains pending.
