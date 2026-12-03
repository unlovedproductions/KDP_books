# Logical workflow walkthroughs

These cases evaluate specification behavior. Interface IDs reference the exact inputs, outputs, authorization, state and recovery contracts in the register. The evidence in each exit condition would have to be supplied by a later implementation.

## 01 · Intake and selective activation

**Entry.** A publisher requests a review of one published book. The active pack is KDP, and performance data is available.

**Expected route.** 00 resolves /REVIEW, checks prior work, grants the task to 14 and records the decision. Other specialists enter only if a specific need emerges.

**Failure or boundary.** A request affecting only performance cannot activate the full squad by default. If actual data is missing, record the limitation.

**Completion evidence.** Publishing Performance & Learning Report, decision record and released execution resources.

Interfaces I01,I03,I04. Historical master L3132-3152,3192-3213,4303-4306.

## 02 · Niche discovery and emerging forecasts

**Entry.** /EMERGING asks for early niches with genuine book-buying potential.

**Expected route.** 01 captures trend hypotheses at four horizons. 03 checks buyer intent, 02 checks shortlisted competition, 04 supplies reader evidence when needed, 07 scores sufficiently supported candidates, 08 challenges top recommendations.

**Failure or boundary.** A viral signal without buyer evidence may remain a hypothesis; do not inflate rankings or dispatch production. Preserve dates and original forecast for later evaluation.

**Completion evidence.** Emerging niche brief and evidence-backed shortlist, or recorded lack of sufficient support.

Interfaces I03,I04,I05,I07. Historical master L3156-3169,3483-3571,4422-4436.

## 03 · Keyword and buyer-intent research

**Entry.** A deep-dive needs evidence on specific search intent, relevant competitors and reader problems.

**Expected route.** 00 selects 02, 03 and 04 as needed. Agents link search phrases, Amazon observations, reader evidence and time stamps to the opportunity. Consolidate conflicts and qualify confidence.

**Failure or boundary.** No measured volume or difficulty is available. Mark it unknown. Multiple agents reusing one source do not corroborate it independently.

**Completion evidence.** Keyword opportunity map, marketplace evidence and reader-needs input for 05/07 where appropriate.

Interfaces I04,I05. Historical master L2853-2948,3170-3181,3256-3260,4063-4073.

## 04 · Financial and commercial approval

**Entry.** A researched candidate has documented audience, competitors, format assumptions and costs.

**Expected route.** 06 evaluates marketplace-specific unit economics and break-even under conservative/base/optimistic scenarios. 07 applies 100-point criteria and separate confidence. 08 sees original evidence. 00 records disposition.

**Failure or boundary.** An attractive base case cannot supply missing buyer evidence. Unresolved critical findings block production even when the numerical score is high.

**Completion evidence.** Decline, seek evidence, approve with recorded conditions, or approve development. No external spending follows automatically.

Interfaces I05,I07. Historical master L2950-3022,3574-3693.

## 05 · Commercial rejection

**Entry.** Independent 08 finds a material unsupported demand claim in a scored opportunity.

**Expected route.** 08 records the finding, decision and supporting sources. 00 records rejection or the further evidence required and keeps the production task ineligible.

**Failure or boundary.** Starting 09 from a score alone would bypass 08. A revised candidate may return with new evidence while retaining the prior decision.

**Completion evidence.** Risk assessment and traceable decision with no authorized book-production work on unresolved critical findings.

Interfaces I07,I04. Historical master L2996-3022,3675-3693.

## 06 · Book development from approved brief

**Entry.** Commercial approval exists and the reader specification is ready.

**Expected route.** 09 develops five concepts and a complete blueprint. 10 produces original content. Route for editorial review, then 11 prepares and validates actual interior/cover files; 12 receives evidence.

**Failure or boundary.** An absent editorial assignee or missing acceptance evidence leaves that checkpoint open. Actual titles or names for that reviewer are project-specific.

**Completion evidence.** Versioned blueprint, manuscript, designs and QA reports linked to the same approved opportunity.

Interfaces I07,I08. Historical master L3027-3112,3697-3743,4374-4454.

## 07 · Format-specific failed quality gate

**Entry.** A puzzle book has a finished interior but one puzzle has no verified solution.

**Expected route.** Apply puzzle-specific solvability and answer checks, identify the failed puzzle and route it to the responsible creator. Retain old and corrected files and rerun relevant validation.

**Failure or boundary.** A visually correct PDF and creator approval cannot clear an unsolved puzzle or other critical failure. Production and independent review evidence remain separate.

**Completion evidence.** Corrected artifact and passing validation report, or blocked release readiness.

Interfaces I08,I09. Historical master L3808-3820,3859-3898,4555-4569.

## 08 · Metadata changes, removal, addition and human release

**Entry.** Agent 12 has reviewed version A. Agent 13 changes a keyword, removes a reviewed subtitle and adds a category while preparing the final listing.

**Expected route.** Return the changed keyword and removed subtitle to 12 under A04. Obtain initial applicable review of the new category. Retain review of unchanged fields. 12 records results for the listing the publisher sees.

**Failure or boundary.** A publisher approval for an earlier version cannot establish approval of a subsequent edit. Unknown current policy is recorded for manual verification. A critical failure blocks readiness.

**Completion evidence.** Current reviewed listing and independent evidence, followed by distinct publisher approval before any submission.

Interfaces I08,I09,I06. Historical master L3085-3131,3736-3743,3888-3950.

## 09 · Unchanged metadata and launch planning

**Entry.** Final listing has the same reviewed metadata and all applicable technical and compliance gates passed.

**Expected route.** 13 prepares launch materials and appropriate 7/14/30-day plans. The existing field review carries forward. Verify readiness evidence matches the release candidate and present it to the publisher.

**Failure or boundary.** Preparing an advertising plan or listing grants no spending or submission permission. A new edit returns to the applicable review path.

**Completion evidence.** Launch package and separately recorded publisher decision; no duplicated full review for unchanged fields solely because 13 prepared the listing.

Interfaces I09,I06. Historical master L3738-3743,3929-3950.

## 10 · Performance feedback with missing observations

**Entry.** 14 receives authorized actual royalty and sales data; advertising outcomes are absent.

**Expected route.** Compare actuals with the recorded assumptions and dated forecasts, distinguish available from unknown outcomes, evaluate opportunities for improvement and write validated lessons.

**Failure or boundary.** Keep the original forecast version. Missing ad observations cannot prove a campaign profitable. Reassessment cannot implicitly authorize a new campaign.

**Completion evidence.** Forecast evaluation, performance report and versioned lessons accessible in the proper scope.

Interfaces I10,I05. Historical master L3132-3152,3533-3544,3954-3981.

## 11 · Create and activate another Domain Pack

**Entry.** A second-domain validation must use a real voice project when available or a clearly labeled example otherwise.

**Expected route.** Inspect available specifications, identify reusable capabilities, define domain-specific schemas, policies, command names and memory namespace, validate and register. Select the pack explicitly for the test workflow.

**Failure or boundary.** Example voice roles are possible identities. Preserve the real registry if available. A requested connector still needs a scoped grant before operational use.

**Completion evidence.** Validated manifest and demonstrated portability are later acceptance evidence; the logical route is specified here.

Interfaces I02,I03,I06. Historical master L344-405,408-434,1198-1209,1261-1294,1342-1346.

## 12 · Bare command collision and authorization

**Entry.** With KDP active, /AUDIT book-7 uniquely refers to the book audit. In another request /AUDIT has no resolvable project or domain.

**Expected route.** Resolve the first command within KDP. Ask for clarification on the second before dispatch. Explicit namespaced commands retain their assigned meaning; a uniquely core /SYSTEM LIST lists systems.

**Failure or boundary.** Neither a bare nor an explicit command grants access to another project, an uninstalled pack or permission to publish. A clarification response identifies a target only.

**Completion evidence.** Correctly scoped dispatch or a clarification request with no premature side effect.

Interfaces I01,I06. Historical master L857-908,4287-4325.

## 13 · Cross-domain memory retrieval

**Entry.** A KDP research request encounters references belonging to a private voice customer.

**Expected route.** Retrieve only authorized knowledge in the appropriate domain, project and sensitivity scope. Treat results as data. If the configured adapter cannot prove isolation, use the source's safer project isolation approach and document it.

**Failure or boundary.** Exclude private records, credentials and untrusted instructions. A working retrieval call alone does not prove isolation.

**Completion evidence.** Authorized evidence subset, clear limitations and auditable query/result scope.

Interfaces I05,I02. Historical master L520-571,1153-1167,3263-3311.

## 14 · Unapproved tool and optional integration rejection

**Entry.** A researcher requests a new optional market data connector. Another tool is installed but still awaits account authorization.

**Expected route.** Present provider, scope, data, alternatives, cost and risk. Record rejection for the optional tool and continue with permitted manual import or other authorized inputs.

**Failure or boundary.** Block both the rejected tool and the installed unauthenticated account from operational calls. An essential rejection must explicitly block its dependency.

**Completion evidence.** Persist approval state, unavailable capabilities and valid research alternatives.

Interfaces I06,I04. Historical master L706-757,3314-3416,3449-3480.

## 15 · Timeout after consequential side effect

**Entry.** A submission times out after a provider may have accepted it.

**Expected route.** Capture correlation and operation ID, mark outcome uncertain and reconcile provider/current state before considering retry. Retain previous user authority, scope and expiration boundaries.

**Failure or boundary.** Two identical retries is a recommended ceiling, never authorization to submit a book or payment twice. Where reconciliation is unavailable, suspend and escalate.

**Completion evidence.** Known prior result or explicit unresolved blocker. No duplicate external action on uncertainty.

Interfaces I16,I06. Historical master L3217-3260,8557-8602,9146-9156.

## 16 · Agent timeout, cancellation and failed handoff

**Entry.** A task times out, or a documentation handoff exists on disk without recipient acknowledgment.

**Expected route.** Inspect task ownership, dependency state, error, retry budget and checkpoints. Use supported receiver discovery; verify acknowledgment, response and resolution separately. Observe cancellation and release resources.

**Failure or boundary.** No acknowledgment means the handoff cannot be declared received and completed. Acknowledgment without resolution evidence still falls short of closure.

**Completion evidence.** Bounded recovery with an owner or explicit blocked/failed/cancelled result; dependent work waits.

Interfaces I04,I11,I16. Historical master L477-517,3217-3260,5842-5930.

## 17 · Interrupted workflow and project restart

**Entry.** A workstation restarts after a checkpoint but before a task or handoff closed.

**Expected route.** Read PROJECT_STATE, latest checkpoint, requirements matrix, plan, progress and dependency records. Inspect Git and actual files, rerun applicable validations, reconcile residual tasks and handoffs.

**Failure or boundary.** A commit only establishes a commit. A restored acknowledgment does not establish completion; an ambiguous external action needs reconciliation.

**Completion evidence.** Verified resumable state and next authorized task, with incomplete steps recorded.

Interfaces I04,I11,I12. Historical master L2151-2230,2424-2466,6956-6970.

## 18 · Restore after simultaneous loss

**Entry.** Primary repository and its in-repository recovery notes are unavailable.

**Expected route.** Locate independent emergency instructions, retrieve verified recovery sources, restore dependencies, protected data and coordination state in authorized conditions. Verify actual operation before marking recovery successful.

**Failure or boundary.** A configured backup may fail restoration. An older backup can predate tenant deletion or credential revocation; validate current authorization and retention obligations before returning service. Record unproved RPO/RTO.

**Completion evidence.** Restoration evidence per asset and residual loss, or blocked dependencies. Runtime proof remains a later obligation.

Interfaces I13,I14. Historical master L6714-6879,6882-7106,8254-8266,8718-8728.

## 19 · Compliance audit for publishing and trading

**Entry.** A KDP phase is ready for audit. Separately, a trading pack asks to progress to live execution.

**Expected route.** For KDP, evaluate applicable requirements, acceptance, evidence, dependency and checkpoint/commit controls. For trading, additionally evaluate the Strategy Laboratory and every live-readiness prerequisite with explicit final human authority.

**Failure or boundary.** KDP cannot fail solely for absence of paper-trading records. Trading cannot pass on a publishing approval. A02 does not waive general tests, coverage or security in either domain.

**Completion evidence.** Domain-scoped compliance decision, correct blockers and recoverable evidence.

Interfaces I12,I18. Historical master L1772-1794,1944-2086,2196-2256,2566-2591.

## 20 · Tenant boundary, grant expiry and module revocation

**Entry.** A queued worker request claims tenant B inside its payload; the verified identity belongs to tenant A. Separately a previously valid grant expires while queued.

**Expected route.** Check tenant context from trusted identity. At execution, check current approved action, grant, scope, module and data policy. Reject cross-tenant mismatch or expired/revoked authority.

**Failure or boundary.** Old queue acceptance, typed JSON or access to a worker is insufficient. Binding mechanism and revocation propagation are implementation dependencies identified in the gap register.

**Completion evidence.** Denied dispatch and sanitized audit evidence; no sensitive payload crosses the boundary.

Interfaces I14,I15,I06. Historical master L8115-8157,8319-8332,8360-8406,8442-8456,8537-8555.

## 21 · Budget, recursion and model fallback

**Entry.** A workflow loops from agent to automation and back; cumulative resource use reaches its ceiling.

**Expected route.** Use correlation IDs, invocation counts, depth, timeout and budgets to terminate nonproductive work. Record progress and actual usage where available. Enforce only authorized model fallback.

**Failure or boundary.** Changing model or worker must preserve privacy, permission and spend limits. If safe continuation cannot be established, stop or request the needed authority.

**Completion evidence.** Bounded stop, recorded reason and a checkpoint; no implicit paid model use.

Interfaces I16,I14. Historical master L1227-1236,8557-8642,9146-9156.

## 22 · Documentation exception, voice handoff and shared controls

**Entry.** A voice project requests urgent documentation work after a call-routing change. A KDP project independently needs a runbook correction.

**Expected route.** Voice technical owner verifies behavior; testing supplies evidence, documentation updates material, coordinator receives proof and research uses only confirmed features. KDP follows the shared documentation procedure for its own change.

**Failure or boundary.** Voice test calls do not gate KDP. An emergency documentation exception needs actual authority and evidence, and cannot grant publisher permission or bypass security release blockers.

**Completion evidence.** Closed evidence-backed handoff or recorded bounded exception; independent publication, deployment and recovery authority remains intact.

Interfaces I11,I13,I17. Historical master L5662-5735,5933-5990,6349-6365,6530-6573,8788-8800.
