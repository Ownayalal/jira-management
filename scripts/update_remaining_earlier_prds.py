#!/usr/bin/env python3
"""Rewrite active earlier-batch Jira descriptions with repo-grounded PRDs."""
import html
import urllib.parse
from pathlib import Path

from app.jira_client import api_get, do_set_description


def prd(title, repo, refs, current, problem, reqs, acceptance, questions):
    return f"""h2. PRD: {title}

h3. Code evidence
* Repo: {repo}
""" + "\n".join(f"* {r}" for r in refs) + f"""

h3. Current behavior from code
{current}

h3. User problem
{problem}

h3. Product requirements
""" + "\n".join(f"* {r}" for r in reqs) + f"""

h3. Acceptance criteria
""" + "\n".join(f"* {a}" for a in acceptance) + f"""

h3. Open questions
""" + "\n".join(f"* {q}" for q in questions) + "\n"


TICKETS = {
    "YOBO-1867": prd(
        "Add subscription management entrance",
        "new-merchant-portal",
        [
            "src/types/permissions.ts includes org:billing and credits purchase/history permissions.",
            "src/app/(sidebar)/credits/page.tsx and src/components/credits/CreditManager.tsx provide the existing credit/billing surface.",
            "src/server/credit-api/src/routes/credits/index.ts exposes packages, balance, transactions, consume, reserve, confirm, and cancel endpoints.",
        ],
        "The portal has credit and billing primitives, but subscription management is not exposed as a clear merchant entry point. Users can reach credits, but cannot reliably find plan/subscription status, upgrade, cancel, invoice, or payment-method actions from account settings/navigation.",
        "A merchant admin needs one obvious place to manage plan/subscription state instead of asking support for account changes.",
        [
            "Add a Subscription or Billing entrance in the authenticated portal navigation and settings area for users with billing permission.",
            "Show current plan, credit balance, renewal date, invoice history, payment method, and available upgrade paths.",
            "Route credit top-up and subscription actions to the existing credit/billing services where possible.",
            "Gate the page by billing/credits permissions and hide it for unauthorized roles.",
            "Provide empty/error states when no subscription provider data is configured.",
        ],
        [
            "Given a billing admin, when they open settings/navigation, then they can access subscription management in one click.",
            "Given a non-billing user, then the entrance is hidden or disabled by permission.",
            "Given provider data is unavailable, then the page shows a recoverable error rather than blank content.",
        ],
        ["Which billing provider is source of truth for subscription plan state?", "Should credits and subscription be one page or separate tabs?"],
    ),
    "YOBO-1256": prd(
        "Allow API edit presentations",
        "slides",
        [
            "src/app/api/v1/templates/route.ts and src/app/api/v1/templates/[id]/route.ts expose public template discovery.",
            "src/app/api/v1/variables/route.ts supports variable CRUD for presentations.",
            "src/test/api/endpoints.test.ts covers template generation and variable validation through API-key auth.",
        ],
        "The Slides API exposes template discovery/generation and variable operations, but there is no complete external API contract for editing an existing presentation's slides, metadata, or content blocks.",
        "Teams integrating Slides need to update a generated presentation programmatically after creation without opening the editor UI.",
        [
            "Add authenticated API endpoints to read and update presentation metadata, slide order, slide content, and variables.",
            "Validate API-key permissions with separate read and edit scopes.",
            "Preserve editor-compatible slide JSON so API edits remain editable in the UI.",
            "Return structured validation errors for invalid slide/block payloads.",
            "Add tests covering successful edit, permission failure, invalid presentation id, and malformed payload.",
        ],
        [
            "Given a valid API key with edit permission, when a presentation update request is sent, then the presentation is updated and returned.",
            "Given read-only permission, when edit is attempted, then the API returns 403.",
            "Given invalid slide JSON, then no partial update is persisted.",
        ],
        ["Which fields are in scope for v1 edit: metadata only, variables, slide JSON, or all?", "Should edits create presentation versions?"],
    ),
    "YOBO-790": prd(
        "Fix system variables when creating a presentation from a template",
        "slides",
        [
            "src/utils/exportPdf.ts imports getSystemVariables and merges system variables with provided variableValues before export.",
            "src/components/editor/VariablePreviewToggle.tsx owns placeholder/live variable preview behavior.",
            "src/components/templates/TemplatePreview.tsx extracts variables from slides and builds sample data for templates.",
        ],
        "System variables are handled during PDF export and preview, but the template-to-presentation creation flow can miss or fail to resolve them consistently, leaving placeholders in created presentations.",
        "Users expect system variables such as date, org/user, or generated context values to work automatically when a template becomes a presentation.",
        [
            "Audit template creation, preview, and export paths so system variables resolve from one shared source.",
            "Populate system variable defaults at presentation creation time while preserving unresolved placeholders for unsupported variables.",
            "Show unresolved system variables in the editor validation state.",
            "Add tests for template creation with system variables and export with preview enabled/disabled.",
        ],
        [
            "Given a template with system variables, when a presentation is created, then supported system variables are populated.",
            "Given an unsupported system variable, then the editor highlights it instead of silently dropping it.",
            "Given export is run, then the same values used in editor preview appear in the PDF.",
        ],
        ["What is the canonical list of system variables?", "Should system values be snapshotted at creation or evaluated at render/export time?"],
    ),
    "YOBO-772": prd(
        "Support importing presentations from Google Slides",
        "slides",
        [
            "src/types/slide.ts defines presentation/design project types and slide data structures.",
            "src/components/TemplateLibrary.tsx and template APIs already manage reusable presentation templates.",
            "src/utils/exportPdf.ts exports internal slide documents to PDF, but no Google Slides import route was found in the current code search.",
        ],
        "Slides supports internal templates and export, but importing an existing Google Slides deck into the internal editor format is not implemented.",
        "Users with existing sales or campaign decks need to bring them into Slides without rebuilding each page manually.",
        [
            "Add a Google Slides import entry point from the presentations area.",
            "Authenticate with Google and request the minimum Drive/Slides scopes required.",
            "Convert slides, text boxes, images, shapes, and speaker-safe metadata into the internal slide schema.",
            "Show an import preview with warnings for unsupported elements.",
            "Create a new presentation from the imported deck and preserve original deck attribution.",
        ],
        [
            "Given a valid Google Slides URL, when the user imports it, then a new editable presentation is created.",
            "Given unsupported elements, then import completes with warnings and does not crash.",
            "Given missing permission or private deck access, then the user sees an actionable auth/access message.",
        ],
        ["Should import require OAuth or support public-share links first?", "Which Google Slides elements must be supported in v1?"],
    ),
    "YOBO-2590": prd(
        "Align US onboarding email preview with flow detail preview",
        "new-merchant-portal",
        [
            "src/app/onboarding/page.tsx generates proposal and creative previews before finalizing onboarding.",
            "src/server/services/domain/onboarding.service.ts:1056 generates creative previews for platforms and stores them in session.",
            "src/components/workflow/node-config-panel.tsx:850 renders email node template and subject configuration for flow details.",
            "src/server/workflow-api/routes/nodes/index.ts:196 defines email node fields.",
        ],
        "Onboarding preview and flow detail preview are produced by different UI/data paths. Email content can look correct in one place but differ after it becomes an editable flow.",
        "US onboarding users need to trust that the preview they approve is the same email they will later see and edit inside flow details.",
        [
            "Define a shared email preview model for onboarding and flow detail screens.",
            "Use the same template, subject, body, variables, and fallback rendering rules in both places.",
            "Preserve channel-specific copy when an onboarding campaign becomes a workflow/flow.",
            "Show a diff-safe preview or last-generated metadata when content changes after handoff.",
        ],
        [
            "Given an email generated in US onboarding, when the user opens flow detail, then subject/body/variables match the onboarding preview.",
            "Given a missing template, then both previews show the same fallback content.",
            "Given user edits in flow detail, onboarding-generated content is not silently regenerated.",
        ],
        ["Which screen is the source of truth for email preview rendering?", "Should legacy flows be migrated or only new onboarding flows?"],
    ),
    "YOBO-2935": prd(
        "Auto-collapse non-user-related info in chat",
        "ai-saas",
        [
            "src/app/demo/chat/page.tsx embeds the chat widget for local demo/testing.",
            "src/styles/chat-markdown.css defines chat markdown presentation styles.",
            "Search in ai-saas found chat UI routes/styles but no obvious collapse policy for non-user-related context blocks.",
        ],
        "Chat responses can expose long context, metadata, or system-generated sections that are not directly user-facing. The current code search did not show an auto-collapse rule for those sections.",
        "Users need the chat answer to stay readable, with supporting/non-user context available on demand instead of dominating the conversation.",
        [
            "Classify chat response sections into user-facing answer, supporting evidence, system/debug metadata, and non-user-related context.",
            "Auto-collapse non-user-related sections by default in chat UI.",
            "Keep collapsed content accessible through a clear expand/collapse control.",
            "Persist expansion state per message during the session.",
            "Avoid collapsing core answer text or user-requested source details.",
        ],
        [
            "Given a response with debug/context metadata, then that content is collapsed by default.",
            "Given the user expands a collapsed block, then the full content is shown without reflowing earlier messages unexpectedly.",
            "Given a normal short answer, then no unnecessary collapse UI appears.",
        ],
        ["Which response markers identify non-user-related info today?", "Should this apply to merchant chat, AI SaaS chat, or both?"],
    ),
    "YOBO-2312": prd(
        "Show imported Klaviyo segment/list choices",
        "new-merchant-portal",
        [
            "src/server/api/routers/workflow.router.ts:324 fetches internal active segments for workflow config.",
            "src/components/workflow/node-config-panel.tsx renders segment selectors for workflow nodes.",
            "Search did not find a current Klaviyo segment/list import model in new-merchant-portal.",
        ],
        "Workflow and campaign configuration can select internal segments, but imported Klaviyo segment/list inventory is not visible in the same selection surface.",
        "Merchants using Klaviyo need to target or map existing Klaviyo segments without manually recreating them in Yobo.",
        [
            "Add a Klaviyo segment/list source to the segment selection data model.",
            "Show source labels for Yobo segment, Klaviyo segment, and Klaviyo list.",
            "Handle sync status, last synced time, and unavailable/deleted Klaviyo records.",
            "Prevent selecting stale external lists unless the user refreshes or confirms.",
        ],
        [
            "Given synced Klaviyo segments, when opening campaign/workflow segment selector, then Klaviyo records appear with source labels.",
            "Given no Klaviyo connection, then the UI shows only Yobo segments and no broken external section.",
            "Given a stale external segment, then the UI identifies it and blocks unsafe targeting.",
        ],
        ["Where is Klaviyo sync implemented, if it lives outside this repo?", "Should Klaviyo lists and segments be selectable together or separated?"],
    ),
    "YOBO-2295": prd(
        "Add message history for sent-but-opted-out users",
        "new-merchant-portal",
        [
            "src/server/services/domain/promotion.service.ts:722 marks channel delivery as a future queue/TODO.",
            "src/server/api/routers/promotion-messages.router.ts manages promotion message save and WhatsApp template status.",
            "src/app/(org)/customers/page.tsx tracks WhatsApp opt-in at customer creation.",
        ],
        "The product needs visibility into users who were targeted/sent but opted out. Current code has customer opt-in fields and promotion message content, but no clear message-history view for opted-out recipients.",
        "Operators need to investigate deliverability and opt-out behavior without guessing whether a user was excluded, sent, failed, or opted out after receiving a message.",
        [
            "Store message delivery attempts and outcomes per customer/channel, including opted-out state at send time.",
            "Add a customer or campaign message history view that includes sent, skipped, failed, and opted-out records.",
            "Show why a user was not sent when opt-out rules blocked delivery.",
            "Protect PII and channel identifiers according to existing permission rules.",
        ],
        [
            "Given a customer opted out before send, then history records a skipped/opted-out entry.",
            "Given a customer opts out after receiving a message, then the delivered message remains visible with later opt-out status.",
            "Given a campaign report is opened, opted-out send outcomes are countable and inspectable.",
        ],
        ["Which table/service owns final delivery events today?", "Should history include message content snapshot or only metadata?"],
    ),
    "YOBO-1392": prd(
        "Add referral program to merchant portal",
        "new-merchant-portal",
        [
            "src/app/(org)/campaigns/[uuid]/promotions/[promotionUuid]/page.tsx provides campaign promotion editing surfaces.",
            "src/server/services/domain/promotion.service.ts handles promotion creation and default channel behavior.",
            "src/server/services/domain/offer.service.ts and segment service own offer/segment validation.",
        ],
        "Campaigns and offers exist in the merchant portal, but referral-program setup is not represented as a first-class merchant workflow.",
        "Merchants need to configure referral incentives and track referral participation directly in the portal instead of relying on backoffice/manual setup.",
        [
            "Add referral program entry point under campaigns/offers or a dedicated growth program section.",
            "Support referral reward, referee reward, eligibility, channels, and start/end dates.",
            "Generate share/referral links or codes per customer where supported.",
            "Track referral sends, signups/conversions, reward status, and fraud/duplicate prevention signals.",
        ],
        [
            "Given a merchant creates a referral program, then it is saved with reward rules and channel configuration.",
            "Given a customer referral converts, then the program records referrer/referee and reward state.",
            "Given a merchant views program analytics, then referral conversion and reward counts are visible.",
        ],
        ["Is referral fulfillment handled inside Merchant Portal or an external CMS/service?", "What reward types are allowed for v1?"],
    ),
    "YOBO-1416": prd(
        "Fix calculation failure when creating a message",
        "new-merchant-portal",
        [
            "src/server/api/routers/promotion-messages.router.ts saves/generates promotion messages and handles credit refund on generation failure.",
            "src/components/campaigns/PromotionDetailView.tsx contains message editing, caption, image, offer, and segment interactions.",
            "src/hooks/use-credits.ts checks/consumes/refunds credits for credit-cost operations.",
        ],
        "Message creation crosses message content, image, segment, offer, and credit calculation paths. Users can hit a calculation error while creating a message and receive unclear recovery guidance.",
        "A merchant creating campaign messages needs cost/recipient calculations to be reliable before save/send, with exact errors when required data is missing.",
        [
            "Identify the failing calculation path for message creation and centralize validation before calculation.",
            "Validate required inputs: channel, segment, offer, image/content, recipients, and credit rule.",
            "Return field-specific errors instead of generic calculation failure.",
            "Do not consume credits when calculation or message creation fails.",
        ],
        [
            "Given missing segment/offer/recipient data, then create-message is blocked with a precise validation error.",
            "Given credit calculation fails, then no message is saved and no credits are consumed.",
            "Given valid inputs, then cost/recipient estimate appears and the message can be saved.",
        ],
        ["What exact calculation is failing: credit cost, recipient count, promotion value, or template variables?", "Should this be fixed in UI validation or server calculation first?"],
    ),
    "YOBO-832": prd(
        "Improve Dashboard Active Campaigns tab UX",
        "new-merchant-portal",
        [
            "src/app/(org)/dashboard/dashboard-client.tsx renders dashboard cards and mock outlet ranking data.",
            "src/app/(org)/campaigns/page.tsx lists campaigns with loading skeletons and campaign status columns.",
            "src/components/campaigns/AllPromotionsList.tsx and StrategiesList.tsx provide campaign/promotion list patterns.",
        ],
        "The dashboard surfaces campaign metrics but the Active Campaigns tab is not optimized for scanning campaign state, next action, and performance.",
        "Merchant users open the dashboard to know which campaigns are active, which need attention, and where to click next.",
        [
            "Redesign Active Campaigns tab for quick scanning: campaign name, status, active dates, channel, sent, redeemed, revenue, and next action.",
            "Use existing campaign list/detail routes for navigation.",
            "Add clear empty, loading, and error states.",
            "Prioritize actionable campaigns before informational rows.",
        ],
        [
            "Given active campaigns exist, then the dashboard shows the most relevant active campaigns with metrics and direct links.",
            "Given no active campaigns, then the tab shows a useful empty state with create/start action.",
            "Given campaign data is loading, then skeletons preserve layout and no metric cards jump.",
        ],
        ["Which metric defines Active Campaigns ranking?", "Should paused/scheduled campaigns appear in this tab?"],
    ),
    "YOBO-1252": prd(
        "Support GTM payment for credit top-up",
        "new-merchant-portal",
        [
            "src/app/(sidebar)/credits/page.tsx hosts the merchant credits UI.",
            "src/components/credits/PackageCards.tsx renders credit package purchase options.",
            "src/server/credit-api/src/routes/credits/index.ts exposes packages and credit transaction endpoints.",
            "src/server/credit-api/src/plugins/config.ts reads Stripe configuration when available.",
        ],
        "Credit balances and packages exist, but GTM top-up payment must be complete enough for merchants to buy credits and immediately continue campaign generation.",
        "GTM users blocked by low credits need a fast and trustworthy top-up flow without leaving the task they were trying to complete.",
        [
            "Add a payment-backed top-up path from low-credit states and the credits page.",
            "Show packages, price, credits received, tax/invoice expectation, and payment status.",
            "On successful payment, update credit balance and return the user to their original GTM action.",
            "Handle payment failure, cancellation, duplicate callbacks, and pending confirmation.",
        ],
        [
            "Given insufficient credits, when the user chooses top-up, then they can purchase a credit package.",
            "Given payment succeeds, then credit balance updates and the original blocked action can resume.",
            "Given webhook/callback repeats, then credits are not granted twice.",
        ],
        ["Is Stripe the production payment provider for this top-up flow?", "Should invoices be generated by the payment provider or Yobo?"],
    ),
    "YOBO-2362": prd(
        "Support downloading generated US onboarding plan",
        "new-merchant-portal",
        [
            "src/app/onboarding/page.tsx routes users through analysis, proposal, and launch states.",
            "src/server/services/domain/onboarding.service.ts:1196 returns generated proposal, campaign, offer, segment, imageData, and creativePreviews.",
            "src/components/onboarding/ProposalPreview.tsx renders the proposal review UI.",
        ],
        "US onboarding generates a campaign plan/proposal, but users need a durable download artifact they can review, share, or keep outside the portal.",
        "A merchant evaluating onboarding output needs to download the plan before or after account creation.",
        [
            "Add a Download Plan action in the US onboarding proposal review flow.",
            "Generate a readable PDF or document containing business analysis, campaign plan, offer, segment, channels, creative previews, and rationale.",
            "Use current session/proposal data without requiring final campaign activation.",
            "Handle expired sessions and missing proposal data with a clear recovery path.",
        ],
        [
            "Given a generated proposal, when the user clicks Download Plan, then a file downloads with the current plan content.",
            "Given the user edited the proposal, then the download reflects the edited content.",
            "Given no proposal exists, then download is unavailable with a clear message.",
        ],
        ["What output format is required: PDF, HTML, DOCX, or markdown?", "Should downloads be stored in S3 or generated on demand?"],
    ),
    "YOBO-849": prd(
        "Improve Backoffice Message Sender UX",
        "new-merchant-portal",
        [
            "src/server/services/domain/promotion.service.ts:722 marks actual channel delivery as future queue integration.",
            "src/components/campaigns/SendToWhatsAppDialog.tsx and SendToWhatsAppDialog variants provide send-to-number flows.",
            "src/server/api/routers/promotion-messages.router.ts handles WhatsApp template creation and approval metadata.",
        ],
        "Backoffice can manage campaign/message content, but sending UX needs a safer operator workflow for selecting sender/channel, previewing content, and understanding delivery status.",
        "Operators sending or testing messages need fewer hidden steps and fewer ways to send the wrong content to the wrong audience.",
        [
            "Create a clear sender workflow for BO: select campaign/message, choose channel/sender, preview rendered content, select recipient/audience, confirm send.",
            "Surface template approval status and sender availability before send.",
            "Separate test send from production send.",
            "Show delivery result and error states after send.",
        ],
        [
            "Given an unapproved WhatsApp template, then production send is blocked with status guidance.",
            "Given a test send, then only the selected test recipient receives the message.",
            "Given send fails, then BO sees channel-safe failure details and retry guidance.",
        ],
        ["Which backoffice route owns Message Sender today?", "Which roles can production-send from BO?"],
    ),
    "YOBO-2601": prd(
        "Payment UX updates",
        "new-merchant-portal",
        [
            "src/components/credits/CreditManager.tsx, PackageCards.tsx, PurchaseModal.tsx, and TransactionHistory.tsx define the visible credits/payment surfaces.",
            "src/hooks/use-credits.ts centralizes credit balance, consume, refund, and admin operations.",
            "src/server/credit-api/src/routes/credits/index.ts exposes balance, package, transaction, and reservation endpoints.",
        ],
        "Payment/credit management exists but the UX needs clearer states across purchase, pending confirmation, success, failure, history, and balance refresh.",
        "Merchants need payment confidence: what they bought, what it costs, whether it succeeded, and whether their usable balance changed.",
        [
            "Audit and update payment/top-up screens for clear package selection, checkout handoff, status, receipts, and balance refresh.",
            "Add pending/processing states for asynchronous payment confirmation.",
            "Make errors actionable with retry/back controls and provider-safe messages.",
            "Keep transaction history aligned with balance changes.",
        ],
        [
            "Given a successful top-up, then the success state shows purchased credits and refreshed balance.",
            "Given payment is pending, then the UI explains that balance will update after confirmation.",
            "Given payment fails/cancels, then the UI keeps prior balance and offers retry.",
        ],
        ["Which exact screens are in scope for this UX update?", "Should checkout be embedded or redirect-based?"],
    ),
    "YOBO-2368": prd(
        "Support editing generated US onboarding plan",
        "new-merchant-portal",
        [
            "src/app/onboarding/page.tsx stores generated proposal and supports promotion edit/save callbacks.",
            "src/components/onboarding/ProposalPreview.tsx renders generated proposal details.",
            "src/server/services/domain/onboarding.service.ts:2336 updates a promotion inside the session proposal.",
        ],
        "The onboarding plan is generated from analysis, but merchants need to edit plan details before finalizing campaign creation.",
        "A merchant should be able to adjust offer, segment, messaging, schedule, and plan naming without losing the generated structure.",
        [
            "Expose editable fields for generated plan sections: campaign name/objective, offer, segment, messages, schedule, and creative notes.",
            "Save edits into the onboarding session proposal before finalization.",
            "Validate edits with the same constraints used by final campaign creation.",
            "Preserve generated rationale and mark user-edited fields.",
        ],
        [
            "Given a generated plan, when a user edits offer or segment, then final campaign uses the edited values.",
            "Given invalid edits, then finalization is blocked with field-specific errors.",
            "Given the user refreshes within session validity, then edits are retained.",
        ],
        ["Which plan sections are editable in v1?", "Should edits trigger regeneration of dependent creative copy?"],
    ),
    "YOBO-2163": prd(
        "Fix lifecycle name update not working",
        "crm",
        [
            "src/app/api/v1/lifecycles/[uuid]/route.ts handles lifecycle update API requests.",
            "src/extensions/lifecycles/repository.ts owns lifecycle persistence.",
            "src/app/backoffice/kanban/lifecycles/[id]/page.tsx loads the backoffice lifecycle editor.",
        ],
        "CRM exposes lifecycle update routes/editor surfaces, but lifecycle name updates are not reliably persisted or reflected in the UI.",
        "Admins need lifecycle names to remain editable because boards, reports, and GTM processes depend on understandable lifecycle labels.",
        [
            "Trace lifecycle name from editor input through router validation and repository update.",
            "Persist name changes for the correct org/lifecycle only.",
            "Invalidate/refetch lifecycle list, board assignment, and editor data after update.",
            "Show validation errors for duplicate/empty names.",
        ],
        [
            "Given a valid lifecycle rename, when saved, then the lifecycle list and editor show the new name after refresh.",
            "Given an empty name, then save is blocked.",
            "Given another org's lifecycle id, then update is denied or no-op without data leak.",
        ],
        ["Is the bug in tenant lifecycle editor, backoffice kanban editor, or both?", "Are lifecycle names required unique within org/category?"],
    ),
    "YOBO-2281": prd(
        "Let users manually create email flows and sync to Klaviyo",
        "new-merchant-portal",
        [
            "src/app/(org)/workflows/builder/[id]/page.tsx owns the workflow builder page.",
            "src/components/workflow/node-config-panel.tsx:850 configures email action nodes.",
            "src/server/workflow-api/routes/nodes/index.ts:196 defines send-email node schema.",
            "Search found no current Klaviyo flow sync implementation in new-merchant-portal.",
        ],
        "Users can build email-like workflow nodes in Yobo, but syncing manually created email flows to Klaviyo is not represented in the current code.",
        "Merchants want to design flows in Yobo and push them to Klaviyo without rebuilding the same email journey in Klaviyo.",
        [
            "Add a Klaviyo sync action for eligible manually created email workflows.",
            "Map Yobo workflow triggers, conditions, delays, email templates, subjects, and variables into Klaviyo-compatible flow objects.",
            "Show sync readiness checks and unsupported-node warnings before sync.",
            "Store external Klaviyo flow id, sync status, and last sync timestamp.",
        ],
        [
            "Given a supported email workflow, when user syncs to Klaviyo, then external flow id and synced status are stored.",
            "Given unsupported nodes, then sync is blocked with exact unsupported reasons.",
            "Given a subsequent edit, then user can resync and see updated sync time.",
        ],
        ["Which Klaviyo API credentials/integration repo should be used?", "Should Yobo remain source of truth after sync?"],
    ),
    "YOBO-803": prd(
        "Add tags to images for better future generation",
        "new-merchant-portal",
        [
            "src/components/campaigns/ImageLibraryModal.tsx manages image library upload/generated tabs and image selection.",
            "src/server/api/routers/creatives.router.ts handles creative image upload/generation mutations.",
            "src/server/services/domain/business.service.ts supports brand asset tags for guideline/assets.",
        ],
        "Image assets are created and selected, but tagging is inconsistent across image library and generated images. Future image generation cannot reliably learn from or filter prior images.",
        "Merchants and operators need image tags to organize assets and provide better context for future AI generation.",
        [
            "Add tag capture/editing for uploaded and generated campaign images.",
            "Store tags with image/creative asset metadata and return them in image library queries.",
            "Allow filtering/searching images by tags.",
            "Pass selected image tags as context into future image generation prompts.",
        ],
        [
            "Given an uploaded image, user can add/remove tags and see them after refresh.",
            "Given generated images, system-generated tags are saved and editable.",
            "Given image generation uses prior assets, selected tags are included in generation context.",
        ],
        ["Should tags be free-form, controlled vocabulary, or both?", "Do tags belong to creative, brand asset, or a shared media asset table?"],
    ),
    "YOBO-1905": prd(
        "Fix Big Bro loading issue for Analytics GTM",
        "ai-saas / new-merchant-portal",
        [
            "ai-saas src/components/layout/ConnectionMonitor.tsx detects slow loading via performance API.",
            "new-merchant-portal src/components/charts/BaseChartDynamic.tsx and DynamicChart.tsx use loading placeholders for analytics charts.",
            "new-merchant-portal src/app/(org)/dashboard/dashboard-client.tsx renders dashboard analytics areas.",
        ],
        "Analytics/Big Bro loading states can stall or feel broken when data or chart bundles are slow. Existing chart components have skeletons, but the product path needs clear loading, timeout, and retry behavior.",
        "GTM users need analytics pages to communicate whether data is loading, empty, delayed, or failed so they can trust the numbers.",
        [
            "Audit Big Bro analytics data fetch and chart lazy-loading states.",
            "Add stable skeletons for initial load and per-widget refresh.",
            "Detect slow-loading analytics and show retry/contact-support guidance.",
            "Differentiate no-data state from loading and API failure.",
        ],
        [
            "Given analytics data is pending, then charts show stable skeletons without layout jumps.",
            "Given data fetch fails, then the page shows an error with retry.",
            "Given no analytics data, then the page shows an empty state rather than infinite loading.",
        ],
        ["Which route is called Big Bro in production?", "What timeout threshold should switch from loading to slow-load guidance?"],
    ),
    "YOBO-2287": prd(
        "Filter out email campaign messages for workflow",
        "new-merchant-portal",
        [
            "src/server/api/routers/workflow.router.ts:366 fetches WhatsApp templates and :398 includes transactional email template placeholders.",
            "src/components/workflow/node-config-panel.tsx:443 renders email template selector and :850 renders send-email config.",
            "src/server/workflow-api/routes/nodes/index.ts:196 defines send-email node schema.",
        ],
        "Workflow template/config data can mix campaign messages and workflow-eligible templates. Email campaign messages should not appear where workflow nodes expect reusable workflow templates.",
        "Users configuring workflows need clean template lists so they do not accidentally attach a campaign-specific email message to an automation flow.",
        [
            "Define eligibility rules for email templates shown in workflow builder.",
            "Exclude campaign-bound email messages from workflow template selectors.",
            "Show source/category labels for reusable workflow templates.",
            "Add server-side filtering so hidden campaign messages cannot be selected through stale clients.",
        ],
        [
            "Given campaign-specific email messages exist, then they do not appear in workflow email template selector.",
            "Given reusable workflow email templates exist, then they remain selectable.",
            "Given a stale template id is submitted, then the server rejects it if not workflow-eligible.",
        ],
        ["What field identifies campaign-bound versus reusable email templates?", "Should legacy workflows using campaign messages be grandfathered?"],
    ),
    "YOBO-1694": prd(
        "Apply GTM theme to 404 page",
        "new-merchant-portal",
        [
            "src/app/theme-script.tsx loads the active theme CSS and data-user-theme attribute.",
            "src/app/layout.tsx defines global metadata and app shell.",
            "Search found system theme management in src/app/(system)/system/themes/page.tsx.",
        ],
        "The 404 page is missing the GTM visual theme, so users hit an off-brand error experience when a GTM link is invalid.",
        "A merchant or prospect following a GTM link should still see branded navigation/error handling and a clear way back to the intended flow.",
        [
            "Add or update not-found route/page for GTM/public onboarding paths.",
            "Load the active GTM theme, logo, colors, and typography on the 404 page.",
            "Provide context-aware actions: back to onboarding, dashboard, or home depending on auth/path.",
            "Preserve tracking for 404 visits without exposing sensitive path data.",
        ],
        [
            "Given an invalid GTM onboarding URL, then the 404 page uses GTM/Yobo branding.",
            "Given an authenticated user, then the page offers a dashboard/home action.",
            "Given an unauthenticated user, then the page offers a public onboarding/home action.",
        ],
        ["Which GTM paths need custom 404 handling?", "Should global-site 404 and merchant-portal 404 share assets?"],
    ),
    "YOBO-1527": prd(
        "Run GTM pressure test for CRM",
        "crm",
        [
            "src/extensions/clay and src/extensions/gtm-webhooks contain GTM ingest/webhook paths.",
            "src/extensions/kanban and src/extensions/lifecycles own lifecycle/board operations.",
            "src/components/PerformanceMonitor.tsx exists for client-side performance monitoring.",
        ],
        "CRM GTM flows involve Clay ingest, lifecycle placement, webhooks, boards, reports, and lead lists. There is no single pressure-test PRD defining the load cases and pass/fail thresholds.",
        "The team needs confidence CRM can handle GTM launch volume without dropped leads, slow boards, or webhook backlogs.",
        [
            "Define pressure-test scenarios for Clay ingest, lead list loading, lifecycle transitions, webhook dispatch, and reports.",
            "Measure throughput, p95 latency, error rates, duplicate rates, and queue backlog.",
            "Run tests against production-like data volumes and role scopes.",
            "Document bottlenecks and required fixes before GTM launch.",
        ],
        [
            "Given the agreed GTM load profile, then CRM completes ingest and board updates within target p95 latency.",
            "Webhook dispatcher retries/backoff behave within limits and do not duplicate successful deliveries.",
            "Lead/lifecycle pages remain usable under test data volume.",
        ],
        ["What launch volume assumptions should define the pressure test?", "Which environment is approved for load testing?"],
    ),
    "YOBO-916": prd(
        "Use correct segments during plan generation",
        "new-merchant-portal",
        [
            "src/server/services/domain/campaign-plan.service.ts:568 selects focusSegmentIds or falls back to first segments.",
            "src/server/services/domain/campaign-plan.service.ts builds plan preferences from selected segments and context.",
            "src/server/api/routers/workflow.router.ts:324 fetches active segments for configuration data.",
        ],
        "Plan generation can use fallback or stale segments instead of the user-selected/appropriate segments. This produces plans that do not match the merchant's intended audience.",
        "Merchants need generated plans to be grounded in the actual target segment they picked or the segment that the system selected for a clear reason.",
        [
            "Ensure campaign plan generation receives explicit segment ids from the UI when selected.",
            "Validate selected segments belong to the active org and are active.",
            "Show selected segment names/descriptions in the generate confirmation state.",
            "If fallback segments are used, explain the fallback reason in the generated plan metadata.",
        ],
        [
            "Given focusSegmentIds are provided, then only those segments are used in plan context.",
            "Given selected segments are invalid/inactive, then generation is blocked with an error.",
            "Given no segment is selected, then fallback segment selection is visible and deterministic.",
        ],
        ["Which UI path is currently losing segment selection?", "Should plan generation allow multiple focus segments?"],
    ),
    "YOBO-1090": prd(
        "Allow synced product data edits to sync back to Shopify",
        "new-merchant-portal",
        [
            "src/app/(org)/integrations/page.tsx lists Shopify as an integration option.",
            "Search found no complete Shopify product sync service in new-merchant-portal.",
            "src/server/services/domain/business.service.ts and campaign/offer services handle local editable merchant data.",
        ],
        "Synced external data can be viewed/used locally, but editing synced product data and pushing changes back to Shopify is not implemented in the current repo.",
        "Merchants need safe two-way sync for product fields they maintain in Yobo, without overwriting Shopify unexpectedly.",
        [
            "Define editable Shopify-backed product fields and read-only fields.",
            "Store external Shopify product id, sync status, last pulled, last pushed, and conflict state.",
            "Allow user edits locally, validate them against Shopify constraints, and push updates back on explicit sync.",
            "Show conflicts when Shopify changed after the last pull.",
        ],
        [
            "Given an editable synced product field, when user saves and syncs, then Shopify receives the update and local status becomes synced.",
            "Given a conflict, then the user chooses local or Shopify version before sync.",
            "Given an unsupported/read-only field, then the UI prevents editing.",
        ],
        ["Where is product sync implemented today, if outside this repo?", "Which product fields are editable in v1?"],
    ),
    "YOBO-1613": prd(
        "Localize GTM backend error messages",
        "new-merchant-portal",
        [
            "src/server/services/domain/onboarding.service.ts returns many hardcoded English TRPCError messages.",
            "src/server/services/domain/campaign-plan.service.ts returns hardcoded generation/credit errors.",
            "src/components/settings/PreferencesSettings.tsx and OrganizationSettings.tsx include regional/language settings surfaces.",
        ],
        "Backend GTM errors are returned as hardcoded English strings, so localized merchants receive inconsistent UI language and support guidance.",
        "Users need actionable errors in their selected language for onboarding, campaign generation, payments, and messaging failures.",
        [
            "Introduce a backend error code catalog for GTM flows.",
            "Return stable error codes and interpolation params from server services instead of only hardcoded user-facing strings.",
            "Map codes to localized messages in the client or shared i18n layer.",
            "Cover onboarding, plan generation, credits, WhatsApp/auth, campaign/message save, and workflow execution errors.",
        ],
        [
            "Given locale is configured, then GTM flow errors render in that locale.",
            "Given no translation exists, then fallback English is shown with the stable error code logged.",
            "Backend logs retain technical details while UI messages stay user-safe.",
        ],
        ["Which locales are required for this GTM pass?", "Is there an existing i18n library or should we add a minimal catalog?"],
    ),
    "YOBO-1736": prd(
        "Fix Download Brand DNA content mismatch in GTM onboarding",
        "new-merchant-portal",
        [
            "src/server/services/domain/onboarding.service.ts saves scraped source analysis and generated proposal in session.",
            "src/components/business/BrandAssetsSection.tsx supports brand guideline upload/text storage.",
            "src/app/onboarding/page.tsx stores analysis, proposal, imageData, and creativePreviews across the onboarding journey.",
        ],
        "Download Brand DNA content can differ from the on-screen onboarding analysis/brand data, likely because different data snapshots or generators are used.",
        "Merchants need the downloaded Brand DNA to match exactly what they reviewed in onboarding so it can be trusted and shared.",
        [
            "Define one Brand DNA data contract sourced from the onboarding analysis/accepted guideline.",
            "Use the same contract for screen rendering and download generation.",
            "Include generated timestamp, source URL/handle, and version/session id in the download.",
            "Block download when analysis is missing or stale instead of generating mismatched fallback content.",
        ],
        [
            "Given Brand DNA is shown in onboarding, then downloaded file contains the same sections and values.",
            "Given user edits Brand DNA before download, then the download reflects those edits.",
            "Given session data is expired/missing, then download is unavailable with recovery action.",
        ],
        ["What exact fields were mismatched in the bug report?", "Should Brand DNA be persisted after onboarding finalization?"],
    ),
    "YOBO-1154": prd(
        "Fix asset library refresh after new image generation",
        "new-merchant-portal",
        [
            "src/components/campaigns/ImageLibraryModal.tsx manages generated/uploaded image tabs, refresh states, and image selection.",
            "src/server/api/routers/creatives.router.ts handles creative image generation/upload mutations.",
            "src/components/ui/smart-image.tsx handles lazy image rendering.",
        ],
        "After a new image is generated, the asset library can fail to refresh, leaving users unable to select the newest image without closing/reopening or manually refreshing.",
        "Users generating campaign creative need immediate access to the new image in the library so they can continue editing without losing context.",
        [
            "Invalidate/refetch image library queries after image generation succeeds.",
            "Insert generated image optimistically or show a post-generation refresh state.",
            "Keep generated/uploaded tab filters and pagination stable after refresh.",
            "Handle S3/image processing delay with retry/backoff and visible status.",
        ],
        [
            "Given image generation succeeds, then the new image appears in the library without closing the modal.",
            "Given image processing is delayed, then UI shows pending/refreshing state and eventually displays the asset.",
            "Given generation fails, then no stale placeholder is added.",
        ],
        ["Which image query key/cache owns the library list?", "Should the newly generated image auto-select after refresh?"],
    ),
    "YOBO-2657": prd(
        "Hide Regenerate for pending Growth audit pages",
        "crm",
        [
            "src/extensions/audits/lib/generator.ts owns audit generation logic.",
            "src/extensions/clay/webhook service can create pending audits for companies.",
            "Search found audit/growth pages and generator code, but the regenerate button visibility needs status gating.",
        ],
        "Growth audit pages can show Regenerate even while the audit is pending. That invites duplicate jobs or confusing states before the first audit exists.",
        "CRM users need pending audits to communicate that generation is in progress, not offer actions that cannot succeed yet.",
        [
            "Gate Regenerate visibility by audit status.",
            "Hide or disable Regenerate when status is pending/queued/running.",
            "Show generation progress or pending copy with last updated time.",
            "Allow Regenerate only after generated, failed, or stale states as agreed.",
        ],
        [
            "Given an audit is pending, then Regenerate is not clickable.",
            "Given an audit failed, then Regenerate appears with retry semantics.",
            "Given an audit is generated, then Regenerate appears if the user has permission.",
        ],
        ["What are all audit statuses in production?", "Should pending show disabled button or no button?"],
    ),
    "YOBO-861": prd(
        "Add Social AI Agent",
        "new-merchant-portal",
        [
            "src/server/services/llm/prompts.ts and prompts-gemini.ts define AI campaign and creative generation prompts.",
            "src/server/services/campaign-ai.service.ts includes platform/content guidelines.",
            "src/components/campaigns/PromotionDetailView.tsx and WhatsAppPreview.tsx render campaign/message content editing and preview.",
        ],
        "The portal can generate campaign plans and creative copy, but there is no dedicated Social AI Agent workflow for ongoing social content assistance.",
        "Merchants need a productized assistant that can turn campaign goals, brand assets, and prior posts into social-ready content and recommendations.",
        [
            "Add a Social AI Agent entry point tied to campaign/creative context.",
            "Generate channel-specific captions, post ideas, hashtags, image prompts, and content calendars.",
            "Use brand assets, campaign goals, selected offers/segments, and prior generated images as context.",
            "Allow users to accept, edit, save, or regenerate outputs with credit tracking.",
        ],
        [
            "Given a campaign, when user opens Social AI Agent, then agent has campaign/brand context.",
            "Given generated social content, user can save it into campaign creatives or export/copy it.",
            "Given generation fails, credits are handled according to existing refund rules.",
        ],
        ["Which social channels are in v1?", "Should this be chat-based, wizard-based, or embedded in campaign detail?"],
    ),
    "YOBO-2012": prd(
        "Alert when WhatsApp Meta price changes",
        "new-merchant-portal / n8n",
        [
            "src/server/services/whatsapp.service.ts and src/server/services/whatsapp/whatsapp.service.ts centralize WhatsApp API interactions.",
            "src/server/api/routers/promotion-messages.router.ts manages WhatsApp template creation and status metadata.",
            "Search did not find an existing Meta pricing monitor in new-merchant-portal.",
        ],
        "WhatsApp/Meta pricing changes can affect campaign cost and margins, but no monitoring/alert path is visible in the repo.",
        "Operators need early alerts when WhatsApp pricing changes so they can update budgets, pricing, and customer communication.",
        [
            "Create a scheduled monitor or n8n workflow to fetch Meta WhatsApp pricing from the approved source.",
            "Compare current prices against last stored prices by country/category.",
            "Alert configured channels when changes are detected, including old price, new price, region, category, and effective date.",
            "Persist price snapshots and alert history.",
        ],
        [
            "Given Meta price changes, then an alert is sent once per changed region/category.",
            "Given no change, then no noisy alert is sent.",
            "Given pricing source fails, then ops receives a monitor failure alert after retry threshold.",
        ],
        ["What source should be authoritative for Meta WhatsApp prices?", "Where should alerts go: Slack, email, Jira, or n8n only?"],
    ),
    "YOBO-1609": prd(
        "Allow AI image generation during GTM QC upload flow",
        "new-merchant-portal",
        [
            "src/components/campaigns/ImageLibraryModal.tsx supports generated/uploaded image tabs.",
            "src/components/campaigns/AIImageGenerationModal.tsx provides AI image generation UI.",
            "src/server/api/routers/creatives.router.ts handles image generation and active image source updates.",
        ],
        "QC users can upload/select images, but the QC flow needs direct AI generation so missing or low-quality images can be fixed without leaving the review flow.",
        "Operators reviewing GTM creative need to generate replacement images in context and attach them to the campaign/message being reviewed.",
        [
            "Add AI Generate Image action to the GTM QC image upload/selection flow.",
            "Seed prompt context from campaign, offer, segment, brand assets, and current caption.",
            "Save generated image into the asset library and attach/select it for the current message.",
            "Keep upload/manual selection available as fallback.",
        ],
        [
            "Given QC flow lacks a usable image, then operator can generate an AI image without navigating away.",
            "Given generation succeeds, then the image is saved and selectable/attached to the message.",
            "Given generation fails, then upload flow remains available and no broken asset is attached.",
        ],
        ["Where is the GTM QC route in production?", "Should generated QC images consume merchant or ops credits?"],
    ),
    "YOBO-798": prd(
        "Add workflow test-run function",
        "new-merchant-portal",
        [
            "src/app/(org)/workflows/builder/[id]/page.tsx owns workflow builder.",
            "src/server/api/routers/workflow.router.ts:163 starts workflow execution and :198 fetches execution details.",
            "src/server/workflow-api/workers/execution.ts simulates some channel actions and runs workflow nodes.",
        ],
        "Workflow execution exists, but builders need a first-class test run that executes with sample context and no production side effects.",
        "Users need to validate automation logic before publishing workflows to real customers.",
        [
            "Add Test Run action for draft workflows.",
            "Let user provide sample customer/event variables.",
            "Execute workflow in test mode, marking side-effect nodes as simulated or test-send only.",
            "Show per-node inputs, outputs, branch decisions, timing, and errors.",
        ],
        [
            "Given a draft workflow, user can run it with sample data and inspect every node result.",
            "Given side-effect nodes, production sends/status changes do not occur in test mode.",
            "Given validation errors, test run identifies the node and required fix.",
        ],
        ["Should test run use current canvas state before saving?", "Which node types need real test side effects versus simulation?"],
    ),
    "YOBO-1203": prd(
        "Support third-party message sends across channels",
        "new-merchant-portal",
        [
            "src/server/services/domain/promotion.service.ts:722 notes future queue/delivery integration for WhatsApp, Email, etc.",
            "src/server/workflow-api/routes/nodes/index.ts defines WhatsApp and email send action nodes.",
            "src/server/services/whatsapp.service.ts implements WhatsApp provider calls.",
        ],
        "The portal has channel-specific pieces but does not expose a generalized third-party send framework for other providers/channels.",
        "Merchants want Yobo campaigns to send through approved third-party channels without bespoke one-off code for each provider.",
        [
            "Define a channel provider abstraction for send, template render, status callback, and error mapping.",
            "Support registering third-party providers by org/channel.",
            "Expose provider selection in campaign/workflow message configuration.",
            "Persist delivery events with provider message id and channel status.",
        ],
        [
            "Given an org has a configured provider, then eligible campaign/workflow messages can send through it.",
            "Given provider failure, then delivery history records normalized status and provider-safe error.",
            "Given no provider is configured, then send actions are disabled with setup guidance.",
        ],
        ["Which third-party channels/providers are required first?", "Should this live in workflow-api, promotion service, or a shared messaging service?"],
    ),
    "YOBO-2283": prd(
        "Let users manually create WhatsApp campaign flows from a campaign",
        "new-merchant-portal",
        [
            "src/app/(no-sidebar)/campaigns/[uuid]/detail/page.tsx shows campaign detail and promotion/message editing.",
            "src/app/(org)/workflows/builder/[id]/page.tsx is the workflow builder.",
            "src/server/workflow-api/routes/nodes/index.ts defines WhatsApp send node configuration.",
        ],
        "Campaign users can edit messages/promotions, but there is no clear path to turn a campaign into a manually editable WhatsApp flow.",
        "Merchants need to build follow-up WhatsApp journeys from a campaign without starting workflow design from a blank canvas.",
        [
            "Add Create WhatsApp Flow action from campaign detail/promotion detail.",
            "Prefill workflow name, trigger, target segment, offer, WhatsApp template/message, and campaign link.",
            "Open the workflow builder in draft mode for manual edits.",
            "Store source campaign/promotion ids on the workflow for traceability.",
        ],
        [
            "Given a campaign with WhatsApp message, user can create a draft workflow from it.",
            "Draft workflow contains campaign segment/offer/message context.",
            "Publishing the workflow does not alter the original campaign unless explicitly confirmed.",
        ],
        ["Which trigger should the generated WhatsApp flow use by default?", "Can one campaign create multiple flows?"],
    ),
    "YOBO-2272": prd(
        "Add YoboLabs Need Attention notification in CRM",
        "crm",
        [
            "src/extensions/leads/components/LeadsPage.tsx includes a needsAttention filter in query dependencies.",
            "src/extensions/dashboard/repository.ts supports assignee/task/dashboard aggregation.",
            "src/extensions/tasks components manage task queues and assignee views.",
        ],
        "CRM has lead/task surfaces and a needsAttention filter, but users need proactive YoboLabs notifications when records require action.",
        "Sales/CS users should not have to manually scan every lead/deal/company to find urgent follow-up.",
        [
            "Define Need Attention rules for leads/deals/companies/tasks.",
            "Create notifications when records enter a needs-attention state.",
            "Show notification count and list in CRM navigation/dashboard.",
            "Link each notification to the exact record and required action.",
            "Mark notifications read/resolved when action is completed.",
        ],
        [
            "Given a lead matches a Need Attention rule, then a notification appears for the right users.",
            "Given the user opens the notification, then they land on the relevant record/action.",
            "Given the condition is resolved, then the notification clears or moves to resolved.",
        ],
        ["Which rules define Need Attention for v1?", "Should notifications be per owner, org-wide, or role-based?"],
    ),
    "YOBO-1802": prd(
        "Add delivery details pages for transactions",
        "new-merchant-portal",
        [
            "src/app/(org)/transactions/page.tsx lists external transactions and navigates to transaction detail using sessionStorage.",
            "src/app/(org)/transactions/[uuid]/page.tsx renders transaction details including outlet/customer/order info.",
            "src/server/services/domain/transaction.service.ts owns transaction list/detail/webhook logic.",
        ],
        "Transaction detail pages exist, but delivery-specific details are not modeled as a complete UI surface.",
        "Merchants need delivery status, address, courier, timing, and issue information attached to transactions to resolve customer/order questions.",
        [
            "Add a delivery details section/page for transaction detail.",
            "Display delivery address, status, courier/provider, tracking id, ETA, delivered time, failure reason, and status history when available.",
            "Map external POS/order delivery fields into the transaction detail model.",
            "Show empty states when a transaction has no delivery data.",
        ],
        [
            "Given a delivery transaction, then detail page shows delivery status and timeline.",
            "Given a pickup/non-delivery transaction, then delivery section is omitted or shows not applicable.",
            "Given external delivery data is missing, then page does not crash and shows clear empty state.",
        ],
        ["Which upstream API provides delivery fields?", "Should delivery details be a tab, section, or separate route?"],
    ),
    "YOBO-1492": prd(
        "Add CRM webhook for lifecycle events",
        "crm",
        [
            "src/extensions/gtm-webhooks/dispatcher.ts manages durable GTM webhook delivery.",
            "src/extensions/kanban components define lifecycle transitions and webhooks on state entry.",
            "src/app/api/v1/lifecycles/execute-transition route executes lifecycle transitions.",
        ],
        "CRM has lifecycle and webhook infrastructure, but lifecycle events need a clear webhook product surface for external systems.",
        "Customers and internal GTM systems need to react when CRM records move through lifecycle stages.",
        [
            "Emit webhook events for configured lifecycle transitions/state entries.",
            "Allow admins to configure webhook URL, secret, headers, timeout, and retry policy per lifecycle/state.",
            "Sign outbound events and store delivery logs.",
            "Expose retry and failure diagnostics to authorized users.",
        ],
        [
            "Given a configured lifecycle state webhook, when a record enters the state, then a signed event is queued and delivered.",
            "Given delivery fails, then retry policy applies and logs are visible.",
            "Given no webhook is configured, lifecycle transition still succeeds without external delivery.",
        ],
        ["Should this use existing gtm_webhook_delivery or kanban webhook tables?", "Which lifecycle entity types are in scope first?"],
    ),
    "YOBO-1596": prd(
        "Limit OTP sends per onboarding link per 24 hours",
        "new-merchant-portal",
        [
            "src/server/api/routers/whatsapp-auth.router.ts initializes and verifies WhatsApp OTP sessions.",
            "src/components/onboarding/WhatsAppAuthModal.tsx and WhatsAppAuthModalImproved.tsx collect phone numbers and request codes.",
            "src/server/services/whatsapp/whatsapp.service.ts sends WhatsApp verification codes.",
        ],
        "Onboarding OTP send flow needs rate limiting per onboarding link/session to prevent abuse, cost spikes, and user confusion.",
        "Users should be able to retry legitimate OTP sends, but one onboarding link must not send unlimited codes in 24 hours.",
        [
            "Add server-side rate limit keyed by onboarding link/session and destination phone for OTP send attempts.",
            "Use a 24-hour rolling or fixed window with configurable max sends.",
            "Return retry-after and user-safe error message when limit is reached.",
            "Keep verify attempts separately limited from send attempts.",
            "Log limit hits for abuse monitoring.",
        ],
        [
            "Given max sends reached for an onboarding link within 24 hours, then new OTP send is blocked.",
            "Given the 24-hour window resets, then OTP send is allowed again.",
            "Given a different onboarding link, then limits are isolated unless phone-level abuse rules apply.",
        ],
        ["What is the max sends per onboarding link per 24 hours?", "Should US number special handling share the same counter?"],
    ),
    "YOBO-2660": prd(
        "Send monthly invoices to paid users by email or WhatsApp",
        "new-merchant-portal",
        [
            "src/server/credit-api/src/routes/credits/index.ts exposes credit transaction history and packages.",
            "src/server/services/whatsapp.service.ts handles WhatsApp template sending.",
            "src/server/workflow-api/routes/nodes/index.ts defines send-email and WhatsApp action nodes.",
        ],
        "Paid users need recurring monthly invoices delivered through their preferred channel. Current credit/payment code tracks transactions, but no monthly invoice delivery job is visible.",
        "Merchant admins need invoice records automatically delivered for finance reconciliation.",
        [
            "Generate monthly invoice records for paid organizations from billing/credit purchase data.",
            "Deliver invoices by email and/or WhatsApp based on org preference and verified contact info.",
            "Store invoice delivery status, provider id, and failure reason.",
            "Allow authorized users to resend an invoice from billing/subscription page.",
        ],
        [
            "Given a paid org with billing activity, then monthly invoice is generated after period close.",
            "Given email preference, invoice is sent by email and logged.",
            "Given WhatsApp preference and verified number, invoice notification is sent by WhatsApp.",
            "Given delivery fails, user/admin can see failure and resend.",
        ],
        ["What system creates the authoritative invoice PDF/number?", "Should monthly invoices include credit usage or only purchases/subscription fees?"],
    ),
    "YOBO-2322": prd(
        "Follow branding color across Global Site and Merchant Portal",
        "global-site / new-merchant-portal",
        [
            "global-site index.html includes YoboLabs brand metadata and JSON-LD.",
            "new-merchant-portal src/app/theme-script.tsx loads active theme CSS.",
            "new-merchant-portal src/components/business/BrandAssetsSection.tsx manages brand colors/assets.",
            "new-merchant-portal src/app/(system)/system/themes/page.tsx manages themes.",
        ],
        "Brand colors can drift across the global site, merchant portal, generated assets, and GTM pages because brand/theme sources are not consistently applied.",
        "Users and prospects need a consistent Yobo/merchant-branded experience across landing pages, onboarding, portal screens, and generated content.",
        [
            "Define brand color source of truth for Yobo global pages and merchant-specific portal themes.",
            "Apply tokenized colors across global-site and merchant portal surfaces.",
            "Ensure onboarding, 404, payments, campaign preview, and generated downloads use the correct theme.",
            "Add visual QA checklist for primary screens and light/dark theme states.",
        ],
        [
            "Global site pages use approved Yobo colors consistently.",
            "Merchant portal pages use active org/user theme without fallback flashes.",
            "Generated/downloaded artifacts use the selected brand palette where applicable.",
        ],
        ["Which brand palette should win when Yobo theme and merchant brand conflict?", "Do we need a shared package for design tokens?"],
    ),
    "YOBO-1355": prd(
        "Show workflow id in executions list",
        "new-merchant-portal",
        [
            "src/server/api/routers/workflow.router.ts:179 fetches execution history and :198 fetches execution details.",
            "src/server/services/domain/workflow.service.ts owns workflow data operations.",
            "src/app/(org)/workflows/builder/[id]/page.tsx loads workflows by id.",
        ],
        "Execution lists do not expose enough workflow identity context for debugging. Users need to see the workflow id alongside execution records.",
        "Operators investigating failed or delayed executions need to connect each execution back to the exact workflow definition.",
        [
            "Add workflow id and workflow name to execution list rows/API response.",
            "Link workflow id/name to the workflow builder/detail route when user has permission.",
            "Support copying workflow id for support/debugging.",
            "Preserve existing filtering and pagination behavior.",
        ],
        [
            "Given execution history loads, then every row displays workflow id.",
            "Given user can read the workflow, workflow id/name links to its detail/builder page.",
            "Given workflow was deleted/archived, execution still shows stored workflow id.",
        ],
        ["Should the displayed id be database id, UUID, or both?", "Which executions list route is the target screen?"],
    ),
    "YOBO-1193": prd(
        "Allow WhatsApp number setup from merchant side",
        "new-merchant-portal",
        [
            "src/components/business/BusinessProfileForm.tsx includes WhatsApp number verification UI and toast states.",
            "src/server/api/routers/whatsapp-auth.router.ts includes linking/removing WhatsApp number procedures.",
            "src/components/onboarding/WhatsAppAuthModal.tsx and Improved variant handle WhatsApp verification during onboarding.",
        ],
        "WhatsApp verification exists in onboarding/auth paths, but merchants need a self-serve settings flow to configure the business sending/contact number.",
        "Merchant admins should not rely on BO/support to set up or change WhatsApp numbers used for messaging.",
        [
            "Add WhatsApp number setup/edit flow in merchant business/settings area.",
            "Verify the number before it becomes active for messaging.",
            "Show current verified status, last verified time, and remove/change actions.",
            "Prevent unverified numbers from being used as sender/contact numbers.",
        ],
        [
            "Given merchant admin enters a WhatsApp number, then verification starts and status is shown.",
            "Given verification succeeds, then number becomes active for the organization.",
            "Given number is removed, then channel send setup reflects missing verified number.",
        ],
        ["Is this for sender number, contact number, login auth number, or all three?", "Which roles can change org WhatsApp number?"],
    ),
    "YOBO-851": prd(
        "Apply timezone handling for timestamps",
        "new-merchant-portal",
        [
            "src/components/settings/OrganizationSettings.tsx includes regional settings and currency locale.",
            "src/components/settings/PreferencesSettings.tsx includes language/regional preferences.",
            "src/app/(org)/transactions/page.tsx formats transactionDate and updatedAt from external data.",
            "src/server/services/domain/transaction.service.ts handles transaction timestamps.",
        ],
        "Timestamps are rendered in several surfaces, but timezone source of truth is unclear. Users can see confusing dates/times when org/user timezone differs from server or upstream systems.",
        "Merchants need campaign, transaction, message, and workflow timestamps to match their business timezone.",
        [
            "Define timezone precedence: user preference, org setting, outlet setting, then browser/server fallback.",
            "Persist timezone in org/user settings as needed.",
            "Format timestamps consistently across transactions, campaigns, messages, workflows, and reports.",
            "Keep UTC storage while converting only for display and schedule input.",
        ],
        [
            "Given org timezone is set, then transaction/campaign timestamps display in that timezone.",
            "Given user timezone override exists, then user-facing timestamps follow override where intended.",
            "Given schedules are created, then submitted times convert correctly to UTC for storage/execution.",
        ],
        ["Should outlet timezone ever override org timezone?", "Which timestamp surfaces are highest priority?"],
    ),
    "YOBO-1844": prd(
        "Backoffice message send report for all platforms",
        "new-merchant-portal",
        [
            "src/server/api/routers/promotion-messages.router.ts manages promotion message and WhatsApp template metadata.",
            "src/server/services/domain/promotion.service.ts includes future channel delivery queue TODO.",
            "src/server/workflow-api/routes/nodes/index.ts defines WhatsApp and email send nodes.",
        ],
        "Backoffice lacks a consolidated send report across WhatsApp, email, and future messaging platforms.",
        "Operators need one report to understand send volume, status, failures, templates, platforms, and provider ids.",
        [
            "Create BO report aggregating message sends across all supported platforms.",
            "Include filters for date, org, campaign, platform, sender, status, template, and provider.",
            "Show sent/delivered/failed/skipped/opted-out counts and detailed rows.",
            "Export report for reconciliation and support.",
        ],
        [
            "Given messages were sent across channels, then BO report shows platform-level totals and rows.",
            "Given a provider error exists, then report shows normalized failure reason.",
            "Given filters are applied, then totals and rows update consistently.",
        ],
        ["Which table stores canonical send events today?", "Should report include test sends?"],
    ),
    "YOBO-1369": prd(
        "Keep agent running when switching pages",
        "new-merchant-portal",
        [
            "src/app/onboarding/page.tsx stores onboarding state in Zustand and handles long-running generation/finalization.",
            "src/components/layout/ConnectionMonitor.tsx detects connection/loading issues.",
            "src/app/api/workflow/[...path]/route.ts proxies workflow API requests inside Next app.",
        ],
        "Long-running agent/generation work can stop or lose UI state when a user switches pages. Existing state handling is page-specific and not a durable job model.",
        "Users should be able to navigate while agent work continues, then return to the latest status/result.",
        [
            "Move long-running agent work to durable server-side jobs with job ids.",
            "Persist job status and result independent of the current page component.",
            "Add global or page-level status indicator for in-progress agent tasks.",
            "Resume polling/subscription when user returns to the relevant page.",
        ],
        [
            "Given an agent task is running, when user navigates away and back, then task status is preserved.",
            "Given task completes while user is away, then result is available on return.",
            "Given task fails, then failure state and retry action are shown.",
        ],
        ["Which agent/task type is affected: onboarding, campaign plan, chat, workflow, or all?", "Do we already have a durable job table to reuse?"],
    ),
    "YOBO-2668": prd(
        "Update entity name in email templates",
        "email-template-update / new-merchant-portal",
        [
            "new-merchant-portal src/server/api/routers/workflow.router.ts includes transactional email template placeholders.",
            "new-merchant-portal src/components/workflow/node-config-panel.tsx renders email template selection and variables.",
            "email-template-update repo is available locally for template-specific work.",
        ],
        "Email templates use entity names in copy/variables that need updating. If names are inconsistent, recipients see outdated or incorrect terminology.",
        "Merchants and end users need email templates to use the current product/entity language across transactional and campaign contexts.",
        [
            "Audit email template names, subjects, bodies, and variable labels for outdated entity terminology.",
            "Update templates to the approved entity names.",
            "Ensure variable keys remain backward-compatible or provide migration mapping.",
            "Validate previews and workflow email nodes after template updates.",
        ],
        [
            "Given an updated email template, then subject/body use the approved entity names.",
            "Given existing workflows reference template variables, then they continue to render or show migration guidance.",
            "Given preview is opened, then renamed entity text appears consistently.",
        ],
        ["What are the old and new entity names?", "Which template store is source of truth: repo files, DB seed, Mailgun, or another service?"],
    ),
}


def main():
    keys = list(TICKETS)
    jql = f"key in ({', '.join(keys)})"
    fields = "summary,status,assignee,issuetype,components,description"
    data = api_get(
        "/rest/api/2/search?"
        + urllib.parse.urlencode({"jql": jql, "maxResults": len(keys), "fields": fields})
    )
    issues = {i["key"]: i for i in data.get("issues", [])}
    written = []
    skipped = []
    rendered = []

    for key, desc in TICKETS.items():
        issue = issues.get(key)
        if not issue:
            skipped.append((key, "not returned by Jira"))
            continue
        f = issue.get("fields", {})
        status = (f.get("status") or {}).get("name") or ""
        if status == "Cancelled":
            skipped.append((key, "Cancelled"))
            continue
        do_set_description({"key": key, "description": desc})
        written.append(key)
        rendered.append((key, f.get("summary") or "", status, (f.get("issuetype") or {}).get("name") or "", ", ".join(c.get("name", "") for c in (f.get("components") or [])), desc))

    sections = []
    for key, summary, status, issue_type, comps, desc in rendered:
        sections.append(
            "<section>"
            f"<h2>{html.escape(key)} - {html.escape(summary)}</h2>"
            f"<p><strong>Status:</strong> {html.escape(status)} <strong>Type:</strong> {html.escape(issue_type)} <strong>Components:</strong> {html.escape(comps)}</p>"
            f"<pre>{html.escape(desc)}</pre>"
            "</section>"
        )
    Path("jira_remaining_earlier_code_prd_updates.html").write_text(
        """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Remaining Earlier Code PRDs</title>
<style>body{font-family:Arial,sans-serif;margin:32px;color:#172b4d;line-height:1.5}section{border:1px solid #dfe1e6;border-radius:8px;padding:20px;margin:0 0 24px}pre{white-space:pre-wrap;background:#f7f8fa;padding:16px;border-radius:6px}</style></head><body>
<h1>Remaining Earlier Code-Based PRD Updates</h1>"""
        + "\n".join(sections)
        + "</body></html>\n",
        encoding="utf-8",
    )
    print("WRITTEN", len(written), ", ".join(written))
    print("SKIPPED", len(skipped), "; ".join(f"{k}:{r}" for k, r in skipped))
    print("REPORT", Path("jira_remaining_earlier_code_prd_updates.html").resolve())


if __name__ == "__main__":
    main()
