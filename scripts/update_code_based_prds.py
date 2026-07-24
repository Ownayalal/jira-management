#!/usr/bin/env python3
"""Write code-grounded PRD descriptions for a small Jira batch."""
import html
from pathlib import Path

from app.jira_client import do_set_description, issue_detail


REPORT = Path("jira_code_based_prd_updates.html")


def prd(title, repo, refs, current, problem, journey, requirements, acceptance, open_questions):
    def bullets(items):
        return "\n".join(f"* {item}" for item in items)

    def nums(items):
        return "\n".join(f"# {item}" for item in items)

    return f"""h2. PRD: {title}

h3. Code evidence
* Repo: {repo}
{bullets(refs)}

h3. Current behavior from code
{current}

h3. User problem
{problem}

h3. Target user journey
{nums(journey)}

h3. Product requirements
{bullets(requirements)}

h3. Acceptance criteria
{bullets(acceptance)}

h3. Open questions
{bullets(open_questions)}
"""


TICKETS = {
    "YOBO-2208": {
        "mode": "correction",
        "title": "Let users test send-email workflow nodes",
        "description": prd(
            "Let users test send-email workflow nodes",
            "new-merchant-portal",
            [
                "src/server/workflow-api/routes/nodes/index.ts:196 defines action:send-email with subject, optional template, variables, fromAddress, and replyTo.",
                "src/components/workflow/node-config-panel.tsx:850 renders the send-email node configuration UI.",
                "src/server/workflow-api/workers/execution.ts:449 currently simulates email send execution instead of sending through a provider.",
            ],
            "Users can configure an email action in the workflow builder, but the worker returns 'Email sent (simulated)'. There is no visible test-send path that proves the selected template, subject, variables, and sender configuration work before a workflow is activated.",
            "Workflow owners need confidence that an email flow will render and deliver correctly before they publish it. Without a test-send action, they discover template/provider issues only after real customers enter the workflow.",
            [
                "A merchant opens a workflow and selects a send-email node.",
                "The node config panel exposes a Test Send action once required fields are valid.",
                "The merchant enters or selects one recipient address and triggers the test.",
                "The system renders the selected template with the current variables, sends it through the real email provider path, and returns a success or actionable error.",
                "The workflow remains in draft/test mode and no production audience is queued.",
            ],
            [
                "Add a test-send action for action:send-email from the node config panel.",
                "Validate subject, sender, template/body, variables JSON, and recipient before sending.",
                "Route the test through the same email rendering and delivery integration that production execution uses.",
                "Record the test result on the node or workflow audit trail with timestamp, recipient, provider message id, and failure reason when applicable.",
                "Block production audience side effects during test sends.",
            ],
            [
                "Given a valid send-email node, when the user sends a test, then the recipient receives the rendered email and the UI shows provider success details.",
                "Given invalid variables JSON or missing required sender/subject, when the user clicks Test Send, then the UI blocks the request and identifies the exact invalid field.",
                "Given provider failure, when the test-send call fails, then the UI shows the provider-safe error and the workflow remains editable.",
                "No customer segment, campaign audience, or workflow run is created by a test send.",
            ],
            [
                "Which email provider should be used for production email sending in this repo path?",
                "Should test-send consume credits, and if yes, which credit category?",
            ],
        ),
    },
    "YOBO-1921": {
        "mode": "correction",
        "title": "Auto-build brand guidelines after Instagram or URL scrape",
        "description": prd(
            "Auto-build brand guidelines after Instagram or URL scrape",
            "new-merchant-portal",
            [
                "src/components/onboarding/ConnectSource.tsx:66 validates the entered Instagram handle and sends a formatted Instagram URL into onboarding.",
                "src/server/services/domain/onboarding.service.ts:517 validates the source URL, checks cached Instagram scrape data, scrapes the URL, and converts it into business analysis.",
                "src/server/services/domain/onboarding.service.ts:1018 uses the analysis to generate a campaign proposal and creative previews.",
                "src/components/business/BrandAssetsSection.tsx:653 currently supports manual upload/text entry for brand guidelines.",
            ],
            "The onboarding scrape extracts brand/business signals and uses them for campaign generation, but brand guidelines are still handled as a manual asset/upload flow. The system does not persist an auto-generated guideline artifact for later campaign consistency.",
            "Merchants expect the GTM onboarding scrape to turn their public brand presence into reusable brand rules. Without an auto-generated guideline, later campaign copy and creative decisions can drift from the original brand analysis.",
            [
                "A merchant enters an Instagram handle or supported URL in onboarding.",
                "The system scrapes the source and derives visual, copy, tone, audience, offer, and compliance cues.",
                "After analysis succeeds, the system creates a brand guideline draft tied to the organization.",
                "The merchant reviews, edits, and accepts the guideline before or during proposal review.",
                "Future campaign, creative, and message generation reads the accepted guideline as brand context.",
            ],
            [
                "Generate a structured brand guideline from source analysis after successful scrape.",
                "Include tone of voice, visual style, color cues, content themes, do/don't rules, audience language, and channel-specific notes.",
                "Persist the guideline as an organization brand asset or equivalent reusable brand profile record.",
                "Expose the guideline in the onboarding review flow with edit and accept actions.",
                "Pass the accepted guideline into proposal, creative copy, and image prompt generation.",
            ],
            [
                "Given a successful Instagram scrape, when analysis completes, then a brand guideline draft exists for the org/session.",
                "Given the merchant edits and accepts the guideline, when a proposal is generated, then the accepted guideline is included in the LLM context.",
                "Given a scrape failure, when onboarding cannot analyze the source, then no empty or placeholder guideline is created.",
                "The business setup brand guideline area can show the generated guideline after onboarding completion.",
            ],
            [
                "Should generated guidelines be auto-accepted for low-touch onboarding or require explicit merchant review?",
                "What storage model should own generated guidelines: brand asset, org profile, or a dedicated brand guideline table?",
            ],
        ),
    },
    "YOBO-3000": {
        "mode": "correction",
        "title": "Support lead enrichment from Clay in CRM",
        "description": prd(
            "Support lead enrichment from Clay in CRM",
            "crm",
            [
                "src/extensions/clay/connect.ts:1 documents the inbound Clay connector and mints a per-org webhook URL/secret.",
                "src/app/(settings)/integrations/IntegrationsClient.tsx:420 renders the Clay connection UI with lifecycle and campaign label fields.",
                "src/extensions/webhooks/clay/service.ts:1 processes a Clay row into one company, people, and leads with dedupe and enrichment custom data.",
            ],
            "The repo already contains the backend skeleton for Clay inbound enrichment. Product completion needs to make this reliable and visible for GTM users: connect Clay, receive enriched rows, create/update companies/people/leads, and surface enriched fields where lead owners work.",
            "GTM operators use Clay to enrich outbound prospects, then need those prospects in CRM with enough context to prioritize and follow up. Manual CSV handoff slows the pipeline and loses enrichment details.",
            [
                "An admin connects Clay from CRM integrations and receives the webhook URL and reveal-once secret.",
                "The admin configures Clay's outbound webhook column with that URL and secret.",
                "Clay posts enriched company/contact rows to CRM.",
                "CRM dedupes the company, people, and leads, attaches enrichment fields, and places leads in the configured lifecycle's first GTM state.",
                "Sales users see the enriched fields in lead lists/detail views and can filter or assign follow-up.",
            ],
            [
                "Keep the Clay connection reveal-once secret flow and allow secret rotation.",
                "Ingest Clay rows idempotently by organization, company domain, and contact email/name.",
                "Preserve manually edited owner, status, and notes when a Clay row updates an existing record.",
                "Expose key enrichment fields on leads and companies, including source, campaign label, email status, LinkedIn URLs, Shopify URL, industry, revenue, employee count, and tech stack.",
                "Provide operator-visible success/failure diagnostics for recent Clay webhook deliveries.",
            ],
            [
                "Given a new enriched Clay row, when CRM receives it with a valid secret, then one company, person, and lead are created in the configured lifecycle.",
                "Given a duplicate Clay row, when CRM receives it again, then the existing company/person/lead are updated without duplicate records.",
                "Given an existing manually owned lead, when enrichment refreshes, then owner/status/notes remain unchanged.",
                "Given an invalid secret or missing domain, when the webhook is called, then CRM rejects the row and records a useful diagnostic.",
            ],
            [
                "Which enriched fields must be first-class columns versus custom fields?",
                "Should lead scoring run immediately after Clay ingest or remain a separate phase?",
            ],
        ),
    },
    "YOBO-2979": {
        "mode": "correction",
        "title": "Fix hero image jump at marquee loop boundary",
        "description": prd(
            "Fix hero image jump at marquee loop boundary",
            "global-site",
            [
                "src/components/HeroCardMarquee.tsx:7 splits hero mockups into duplicated scrolling columns and translates the loop by -50%.",
                "src/components/HeroCardMarquee.tsx:12 sets intrinsic image width/height to reserve layout space.",
                "src/hooks/useMobileCarousel.ts:59 starts mobile auto-advance only when the carousel is in view.",
            ],
            "The global-site hero depends on continuous image motion. A visible jump at the end of the image loop makes the first viewport feel broken and can also affect perceived page quality.",
            "Visitors should see a smooth, premium hero animation that loops continuously without layout shift, blank space, duplicated flashes, or sudden jumps.",
            [
                "A visitor lands on the global homepage.",
                "The hero mockup columns load with reserved image space.",
                "The columns animate continuously and loop back to the first image copy without a visible jump.",
                "On mobile, carousel movement starts only when the section is visible and does not skip content while the visitor scrolls.",
            ],
            [
                "Audit the desktop marquee column heights, duplicated image sequence, keyframe distance, and gap/margin math.",
                "Ensure every image has stable dimensions before load and that lazy/eager loading does not alter rendered height mid-loop.",
                "Verify loop boundaries for each column direction and duration.",
                "Keep motion accessible by respecting reduced-motion behavior if the site has that convention.",
            ],
            [
                "On desktop, each hero column loops for at least three full cycles with no visible jump, blank gap, or snap.",
                "On mobile, the carousel does not auto-scroll before it enters the viewport.",
                "Lighthouse or browser performance tooling shows no hero image-driven CLS after initial render.",
                "The fix works across common desktop and mobile viewport widths.",
            ],
            [
                "Which production page path and viewport sizes showed the jump?",
                "Do all hero mockup assets have final production dimensions matching the source constants?",
            ],
        ),
    },
    "YOBO-1170": {
        "mode": "correction",
        "title": "Hide loyalty UI when the organization has no loyalty setup",
        "description": prd(
            "Hide loyalty UI when the organization has no loyalty setup",
            "new-merchant-portal",
            [
                "src/app/(org)/customers/page.tsx and src/app/backoffice/customers/page.tsx include loyalty tier filters and create/edit fields.",
                "src/app/(org)/segments/new/page.tsx:77 and src/app/(org)/segments/[uuid]/page.tsx:112 include Loyalty Tier and Loyalty Points as segmentable fields.",
                "src/components/workflow/node-palette.tsx:85 exposes loyalty-related workflow nodes.",
                "src/server/api/routers/workflow.router.ts:383 fetches unique loyalty tiers for workflow config.",
            ],
            "Loyalty fields appear across customers, segments, and workflow configuration even when an organization has not configured or imported loyalty data. This creates irrelevant controls and can lead users to build unusable segments or workflows.",
            "Merchants without a loyalty program should not see loyalty-specific UI. Merchants with loyalty data should keep the full loyalty experience.",
            [
                "A user opens customers, segments, or workflow builder for an org with no loyalty setup.",
                "The UI hides loyalty filters, columns, creation fields, and workflow nodes.",
                "The same user opens an org with loyalty setup or imported loyalty data.",
                "The UI shows loyalty tiers, points, filters, and workflow nodes as normal.",
            ],
            [
                "Define a single server-side org capability flag for loyalty availability.",
                "Hide loyalty tier/points fields in customer list, customer detail, customer create/edit, segment builders, and workflow node palette when loyalty is unavailable.",
                "Prevent API-created loyalty filters or workflow nodes for orgs without loyalty availability.",
                "Do not delete existing loyalty data; this is display and validation gating only.",
                "Keep existing loyalty behavior unchanged for orgs where loyalty is configured or data exists.",
            ],
            [
                "Given an org with no loyalty data/config, when the customer page loads, then loyalty columns and filters are absent.",
                "Given an org with no loyalty data/config, when the segment builder loads, then Loyalty Tier and Loyalty Points are absent from available fields.",
                "Given an org with no loyalty data/config, when the workflow builder loads, then loyalty nodes are absent.",
                "Given an org with loyalty enabled, all existing loyalty fields and nodes remain visible and usable.",
            ],
            [
                "What is the authoritative signal for loyalty setup: org setting, imported customer fields, integration config, or BO toggle?",
                "Should backoffice users be able to force-show loyalty fields for troubleshooting?",
            ],
        ),
    },
    "YOBO-3078": {
        "mode": "new",
        "title": "Complete the forgot-password flow",
        "description": prd(
            "Complete the forgot-password flow",
            "new-merchant-portal",
            [
                "src/app/(auth)/forgot-password/ForgotPasswordClient.tsx:15 renders the email form and submit button.",
                "src/app/(auth)/forgot-password/ForgotPasswordClient.tsx:33 uses type=submit but no submit handler, mutation, success state, or error handling is implemented.",
                "src/app/(auth)/reset-password/ResetPasswordClient.tsx exists as the destination form for setting a new password.",
            ],
            "The forgot-password page presents a reset-link form, but the client has no submission behavior. Users who forget their password cannot start a reset flow from this UI.",
            "A merchant user locked out of the portal needs a self-serve way to request a reset link, receive clear feedback, and set a new password without contacting support.",
            [
                "The user clicks Forgot password from login.",
                "The user enters their email and submits.",
                "The system requests a reset token/link for the matching account and sends it through the approved email channel.",
                "The UI shows a neutral success message that does not reveal whether the email exists.",
                "The user opens the reset link, sets a new password, and returns to login.",
            ],
            [
                "Add a submit handler and API/mutation path for requesting password reset email.",
                "Use neutral responses for existing and non-existing emails to prevent account enumeration.",
                "Rate-limit reset requests by email and client/IP context.",
                "Generate time-limited, single-use reset tokens and validate them on the reset-password page.",
                "Show loading, success, validation, expired-link, and resend states.",
            ],
            [
                "Given a valid email, when the user submits forgot password, then the UI shows a neutral success state and a reset email is sent.",
                "Given an unknown email, when the user submits, then the same neutral success state is shown.",
                "Given rapid repeated requests, when the threshold is exceeded, then the system rate-limits the request.",
                "Given an expired or used token, when the reset page loads, then the user sees an expired-link state and can request a new email.",
            ],
            [
                "Which mail provider and template should send reset emails?",
                "What token lifetime is required for merchant users?",
            ],
        ),
    },
    "YOBO-2698": {
        "mode": "new",
        "title": "Filter customers and transactions by outlet",
        "description": prd(
            "Filter customers and transactions by outlet",
            "new-merchant-portal",
            [
                "src/db/schema/transactions.ts:58 stores outletId on transactions and indexes it at line 106.",
                "src/server/api/routers/transactions.router.ts:70 passes outletId into transactionService.list.",
                "src/db/schema/transactions.ts:143 listTransactionsSchema currently omits outletId even though the router reads input.outletId.",
                "src/app/(org)/transactions/page.tsx:259 maps external restaurant/outlet info and renders an Outlet column at line 427.",
            ],
            "Outlet data exists on transactions and is displayed in the transaction list, but the user-facing filter path is incomplete. Customers also need outlet-based filtering so merchants can inspect behavior by physical location.",
            "Multi-outlet merchants need to answer operational questions such as 'which customers bought at Outlet A?' and 'which transactions happened at Outlet B?' without exporting data.",
            [
                "A merchant opens Transactions or Customers.",
                "The merchant selects one or more outlets from a filter control.",
                "The table refreshes to only show records associated with the selected outlet scope.",
                "The merchant can clear the filter and return to all-outlet view.",
                "Backoffice users with cross-org access can filter within the selected org without leaking other orgs' outlets.",
            ],
            [
                "Add outletId support to transaction list input validation and server query filtering.",
                "Add outlet filter UI to transaction list using the org's outlet list.",
                "Add outlet filter support to customer list based on transaction history or preferred/favorite outlet, using a clearly defined matching rule.",
                "Show selected outlet chips and preserve filters through pagination and refresh.",
                "Respect org access boundaries for outlet lookup and filtered results.",
            ],
            [
                "Given an outlet selected on Transactions, when the list loads, then every row belongs to that outlet.",
                "Given no outlet selected, when the list loads, then all permitted transactions are shown.",
                "Given an outlet selected on Customers, when the list loads, then customers match the agreed outlet relationship rule.",
                "Given a user without access to an outlet, when they attempt to filter by it, then the API returns no leaked data.",
            ],
            [
                "For customers, should outlet filter mean last purchase outlet, any purchase outlet, preferred outlet, or favorite outlet?",
                "Should the filter support multiple outlets at once?",
            ],
        ),
    },
    "YOBO-2471": {
        "mode": "new",
        "title": "Rich snippets phase 5 for global site",
        "description": prd(
            "Rich snippets phase 5 for global site",
            "global-site",
            [
                "index.html:84 includes Organization JSON-LD.",
                "index.html:101 includes WebSite JSON-LD.",
                "index.html:112 includes FAQPage JSON-LD for the homepage FAQ.",
                "Search did not find broader per-page rich-result schema in src/server for generated routes/pages.",
            ],
            "The global homepage has baseline structured data, but phase 5 needs a deliberate rich-snippet pass across the relevant public pages so search engines can understand the brand, site, FAQs, breadcrumbs, and key offer pages consistently.",
            "Visitors often discover YoboLabs through search. Better structured data helps search results show clearer brand identity and eligible rich results while reducing ambiguity around duplicate brand names.",
            [
                "A search crawler loads the homepage and key public pages.",
                "Each page exposes valid, page-specific structured data that matches visible content.",
                "Google Rich Results Test and Schema validator report no blocking errors.",
                "Search result snippets consistently identify YoboLabs and the relevant page purpose.",
            ],
            [
                "Audit existing JSON-LD and canonical/meta tags across the global site.",
                "Add or refine schema types only where the on-page content supports them, including Organization, WebSite, FAQPage, BreadcrumbList, and relevant page-level schema.",
                "Ensure structured data is generated per page instead of hardcoded incorrectly across unrelated pages.",
                "Keep JSON-LD content synchronized with visible page copy and canonical URLs.",
                "Document validation results for the phase 5 pages.",
            ],
            [
                "Given the homepage, when tested in Rich Results Test, then Organization, WebSite, and FAQPage schema validate without blocking errors.",
                "Given any public page included in phase 5, when crawled, then its JSON-LD uses the correct canonical URL and page-specific name/description.",
                "Given a page without visible FAQ content, then FAQPage schema is not emitted for that page.",
                "No structured data claims content, ratings, or offers that are not visible on the page.",
            ],
            [
                "Which public pages are included in phase 5?",
                "Are there target search snippets or query groups this phase is meant to win?",
            ],
        ),
    },
    "YOBO-2537": {
        "mode": "new",
        "title": "Add quick test-send link for flows",
        "description": prd(
            "Add quick test-send link for flows",
            "new-merchant-portal",
            [
                "src/app/(org)/workflows/builder/[id]/page.tsx owns the workflow builder page.",
                "src/components/workflow/node-config-panel.tsx:850 exposes email node configuration.",
                "src/server/workflow-api/routes/nodes/index.ts:196 defines send-email node schema.",
                "src/server/workflow-api/workers/execution.ts:430 and :449 simulate WhatsApp and email execution in worker code.",
            ],
            "Flow builders can configure message nodes, but there is no quick path to generate a safe test link/run from the builder. Users need a lightweight way to validate a draft flow without setting up a full production audience.",
            "Operators creating flows need to quickly validate branching, message rendering, and channel setup before publishing. A quick test link reduces QA time and prevents broken flows from reaching customers.",
            [
                "A user opens a draft workflow.",
                "The builder shows a quick test action for eligible draft flows.",
                "The user creates a test link or test run with sample customer/context data.",
                "The link/run executes the flow in test mode and shows node-by-node results.",
                "The user fixes any failing node and reruns the test before publishing.",
            ],
            [
                "Add a Quick Test action on the workflow builder for draft/editable workflows.",
                "Generate a test link or test run that uses explicit sample customer/context data.",
                "Execute in test mode with no production audience side effects.",
                "Show per-node status, rendered message previews, and provider-safe errors.",
                "Expire or revoke generated test links to avoid stale test access.",
            ],
            [
                "Given a draft workflow, when the user creates a quick test link, then the link opens a test-only execution view.",
                "Given a workflow with message nodes, when the test runs, then rendered WhatsApp/email content is visible before send.",
                "Given a failing node, when the test completes, then the failing node and reason are shown.",
                "Given a published workflow, quick test cannot mutate production execution state.",
            ],
            [
                "Should the quick test link be shareable outside logged-in users or require portal auth?",
                "Which sample customer fields are mandatory for the first version?",
            ],
        ),
    },
    "YOBO-2936": {
        "mode": "new",
        "title": "Skip Shopify sync when Push offers as active is OFF",
        "description": prd(
            "Skip Shopify sync when Push offers as active is OFF",
            "new-merchant-portal",
            [
                "src/app/(org)/integrations/page.tsx lists Shopify as an integration entry.",
                "Search found no existing Shopify offer-sync service or push-offers toggle logic in src/server.",
                "src/server/services/domain/promotion.service.ts:321 defaults promotions to WhatsApp channel and src/server/services/domain/onboarding.service.ts:1880 creates active promotions from onboarding.",
            ],
            "The ticket describes a merchant setting that controls whether generated/offered promotions are pushed to Shopify as active. The current repo search did not show an implemented Shopify offer-sync path, so the product requirement is to gate any Shopify sync side effect before activation.",
            "Merchants need to stage offers in Yobo without accidentally activating or publishing them in Shopify. When the toggle is OFF, Yobo can keep local campaign/offers but must not push them as active to Shopify.",
            [
                "A merchant or operator configures an org/campaign with Push offers as active set to OFF.",
                "The user creates, edits, or generates a campaign/offer.",
                "Yobo saves the local offer/campaign state.",
                "Any Shopify sync job checks the toggle before attempting activation.",
                "The user can later turn the setting ON and explicitly sync/publish the offer.",
            ],
            [
                "Define and persist the Push offers as active setting at the agreed org, campaign, or integration level.",
                "Before any Shopify offer activation/sync call, read the setting and skip activation when OFF.",
                "Record skipped sync status so operators can see that Shopify was intentionally not updated.",
                "Keep local Yobo campaign/offer creation working when Shopify sync is skipped.",
                "Add tests around generated campaigns, edited offers, and manual sync actions once the Shopify sync path exists.",
            ],
            [
                "Given the setting is OFF, when a campaign offer is generated, then no active-offer Shopify sync is attempted.",
                "Given the setting is OFF, when a manual sync is requested, then the UI explains that activation is disabled unless the user confirms a publish/sync override.",
                "Given the setting is ON, existing Shopify sync behavior runs unchanged.",
                "Skipped syncs are visible in logs/status and are not treated as provider errors.",
            ],
            [
                "Where should the toggle live: org integration settings, campaign settings, or offer settings?",
                "Is there an existing Shopify sync implementation in another repo that should be treated as source of truth?",
            ],
        ),
    },
}


def eligible(detail, mode):
    fields = detail["fields"]
    comps = set(fields.get("components") or [])
    if fields.get("status") != "New":
        return False, "status is not New"
    if fields.get("assignee", {}).get("name") or fields.get("assignee", {}).get("display"):
        return False, "assignee is not empty"
    if fields.get("type") == "Epic":
        return False, "type is Epic"
    if "Slide" in comps:
        return False, "component is Slide"
    if "AI Saas" in comps:
        return False, "component is AI Saas"
    if mode == "new":
        if detail.get("description"):
            return False, "description is not empty"
        if detail.get("attachments"):
            return False, "attachments are not empty"
    return True, ""


def main():
    written = []
    skipped = []
    rendered = []

    for key, spec in TICKETS.items():
        detail = issue_detail(key)
        if not detail.get("ok"):
            skipped.append((key, detail.get("error", "detail fetch failed")))
            continue
        ok, reason = eligible(detail, spec["mode"])
        if not ok:
            skipped.append((key, reason))
            continue
        do_set_description({"key": key, "description": spec["description"]})
        written.append(key)
        rendered.append((key, detail["summary"], detail["fields"], spec["description"]))

    sections = []
    for key, summary, fields, desc in rendered:
        sections.append(
            "<section>"
            f"<h2>{html.escape(key)} - {html.escape(summary)}</h2>"
            f"<p><strong>Status:</strong> {html.escape(fields.get('status') or '')} "
            f"<strong>Type:</strong> {html.escape(fields.get('type') or '')} "
            f"<strong>Components:</strong> {html.escape(', '.join(fields.get('components') or []))}</p>"
            f"<pre>{html.escape(desc)}</pre>"
            "</section>"
        )

    body = "\n".join(sections) or "<p>No tickets were written.</p>"
    REPORT.write_text(
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Code-based Jira PRD updates</title>
<style>
body { font-family: Arial, sans-serif; margin: 32px; color: #172b4d; line-height: 1.5; }
section { border: 1px solid #dfe1e6; border-radius: 8px; padding: 20px; margin: 0 0 24px; }
h1, h2 { margin-top: 0; }
pre { white-space: pre-wrap; background: #f7f8fa; padding: 16px; border-radius: 6px; overflow: auto; }
.meta { color: #5e6c84; }
</style>
</head>
<body>
<h1>Code-based Jira PRD updates</h1>
<p class="meta">Generated from live Jira eligibility checks and repository evidence.</p>
"""
        + body
        + "\n</body>\n</html>\n",
        encoding="utf-8",
    )

    print("WRITTEN", ", ".join(written) if written else "(none)")
    if skipped:
        print("SKIPPED")
        for key, reason in skipped:
            print(f"{key}: {reason}")
    print("REPORT", REPORT.resolve())


if __name__ == "__main__":
    main()
