# Compact fix-version column

User requested a narrower main-table fix-version column and multiple lines for long names, then approved the concrete plan with `yes please`. Completed locally: 200px fix-version cells/header, complete naturally wrapped version text and 176px edit controls. Two scoped files applied after baseline checks. Original HEAD remains 5992bd1e89768b1f97e7d60f242375e1995ed683; branch/index preserved; no commit/push.

Completed scope: one repo, jira-management; UI-only Yes; backend changes None; database schema/data migrations/seeds and live writes None; environment/configuration None; deployment order None. Earlier fixes preserved. Jira tickets 0 under the approved local-app exception. No live Jira change, external send or shared restart.

209 tests passed before implementation, afterward in the isolated worktree and again after local application. Browser regression failed before fix at776.15625px and passed after at200px on desktop/mobile, including long/multiple/unbroken/empty names, reordered columns, Tom Select dropdown opening/cancellation and the301-row native fallback. No runtime errors or mutation requests. Physical-device/touch/keyboard behavior unverified. Independent scoped review: no findings.

Task-owned test server, named browser connection and exact test targets cleaned up and absence verified. Isolated worktree /private/tmp/jira-management-compact-fix-version-20261130 and evidence retained. No pending work/decision/approval. See evidence.md, browser-results.json and cleanup.json.
