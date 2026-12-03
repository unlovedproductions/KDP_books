# KDP-PIN 5.0 · Stage 1 system understanding review

**Decision requested:** Confirm the operating model below and settle the scope of the inherited trading and voice material. The source ledger, definitions, original passages and open decisions accompany this review. This package records the system described by the files. Its operating status in Cursor requires different evidence.

## What the system is for

KDP-PIN helps a publisher decide **which book deserves production resources**, create it, check its actual files, authorize its release and learn from observed results. The reusable asset underneath it is UAN-CORE. Replacing a Domain Pack changes the specialists, research methods, workflows, decision rules, quality tests and artifacts while keeping the orchestration, evidence handling, approvals, memory and operating infrastructure. The source expressly requires a second-domain demonstration to prove that separation. KDP is its first fully specified domain. [M50 L71–103, L252–320, L1206–1209, L2638–2675]

There are two separate commercial questions. Inside the KDP pack, the decision is whether a book has credible buyers, sufficient differentiation, workable economics and achievable production requirements. In the modernization material, the decision is how an operator might package, license, deliver and support the **platform itself** for customers. These decisions use different inputs, owners and evidence. The source assumes neither production capital nor an advertising budget. [M50 L3611–3693, L4813–4827, L8605–8676, L8911–8915]

## Where the system came from

| Master lines | Historical material | Relationship to the whole |
|---|---|---|
| 1–64 | 5.0 front matter | Compiler headings repeat several subjects. Headings alone create no additional agent or squad. |
| 65–1484 | UAN-CORE 1.0 | Defines the reusable system and expressly cites KDP-PIN 4.2 as its reference implementation. |
| 1485–2604 | Cursor Master Prompt Compliance Controller | A note calls it a possible upgrade. Its text demands engineering controls and contains trading-specific obligations. Its last sentence is incomplete. |
| 2605–2618 | 5.0 Part III bridge | Directs integration of publishing, documentation, recovery, security, automation and modernization. |
| 2619–4893 | KDP-PIN 4.2 | Defines the fully specified publishing pack, its named agents, market decisions, book production, independent review, release authority and feedback. |
| 4894–7823 | Enterprise documentation, knowledge integrity and recovery upgrade | Explicitly written for an existing AI Voice Agent project. It adds capabilities while protecting the existing application, roles and work. |
| 7824–9145 | Universal platform modernization, secure n8n and commercial engineering | Assesses an existing platform and sets conditions on automation, sensitive data, tenant isolation and commercial deployment. |
| 9146–9157 | Item 6, recommended orchestration safeguards | Separate short addendum with an explicit retry ceiling. Its earlier numbered context is unavailable here. |
| 9158–9221 | 5.0 Part IV closing directive | Retains the 15 KDP agents and five squads, directs use of the complete controller and calls for the operational upgrades. |

The two precursor files establish **textual ancestry**. Their sections appear in the same order in the master, including the trading fragment in UAN and the enterprise upgrades in KDP. This does not establish authorship dates, version supersession, operating deployments, or the business applicability of every paragraph. The hierarchy file includes exact boundaries, titles and source classification. The crosswalk maps every word-bearing predecessor line to its corresponding master line or lines, including the KDP scoring table flattened during import.

## How a request runs

1. **Intake and selection.** The Universal Commander takes a request in the active domain, retrieves relevant prior work, checks evidence freshness and identifies the smallest sufficient set of capabilities. It builds a dependency graph, estimates resources, checks permissions and dispatches only ready work. The default ceiling of three applies to simultaneous specialist tasks and is configurable. Registered agents can stay idle. The Commander itself can be event-driven. [M50 L174–200, L438–475, L2754–2812]
2. **Contracts and execution.** Each task and artifact has an identity and owner. An agent receives input references, scope, budget, dependencies, permissions and completion criteria. Its result carries evidence, file references, confidence, errors, risks and status. The publishing report also records contradictory findings, IDs, source timestamps, blockers and next-task inputs. Independent tasks can execute concurrently. Resources are released, and shared artifact writes require ownership or conflict protection. [M50 L995–1077, L2787–2812, L3217–3260, L4437–4454]
3. **Evidence and decisions.** Researchers record observations separately from interpretations. Findings carry source, observation and retrieval dates, confidence, freshness and limitations. The Commander retains contradictions and specifies what evidence would resolve them. Several agents repeating one underlying source supply one line of evidence. Independent reviewers can inspect original evidence and block advancement. [M50 L574–602, L628–674, L3256–3260, L3297–3305, L4405–4436]
4. **Delivery and learning.** Validated work becomes an owned, versioned artifact and a user-facing report. Approvals and operational state are recorded separately from semantic lessons. Post-launch metrics let the publisher review forecasts and version scoring rules. The original prediction survives. There is no implied model retraining. [M50 L520–571, L761–792, L3533–3544, L3954–3981, L4422–4436]

### The six planes

| Plane | What it owns | What other planes need from it |
|---|---|---|
| Control | Intake, selection, dependencies, limits, gates and reporting | Execution needs authorized task assignments. The operator needs recorded decisions and status. |
| Agent Execution | Registration, dispatch, coordination, results, retries, cancellation and history | Control needs evidence of actual invocation. Downstream agents need validated outputs. |
| Knowledge & Memory | Semantic knowledge, structured state, evidence and history | Routing and independent review need scoped, current, attributable inputs. |
| Domain Intelligence | Specialist instructions, sources, workflows, scoring, quality and artifacts | The core needs a validated pack manifest and stable namespaced identities. |
| Governance & Security | Identity, permission, approvals, data restrictions, audit and financial controls | All consequential calls need enforceable permission at the action boundary. |
| Operations & Presentation | Commands, views, reports, alerts and approval requests | Human operators need accurate lifecycle states, evidence and documented limits. |

The plane boundaries come from M50 L103–170. The shared contracts are at L995–1077. The domain manifest covers identity, registry, workflows, knowledge, tools, decisions, deliverables and performance. The loader must accommodate specialization without copying the application for each domain. The related architecture register contains the full source passages.

## Who does the work

The 15 universal entries numbered 00–14 are **capability profiles**. Profile 03 is Evidence Verification Specialist. KDP 03 is Keyword Intelligence Analyst. Voice examples use names without matching numerical identifiers. The historical modernization prompt also tells its author to bring 12 professional disciplines to the assessment. Counting all of those as deployed agents would give the wrong architecture. The role registry distinguishes each category and preserves original descriptions and shared role instructions. [M50 L174–248, L344–372, L2816–3155, L7831–7847]

| KDP organization | Original members | Decision or handoff |
|---|---|---|
| Publishing Commander | 00 Publishing Commander | Owns selection, task plan, disagreement handling, recorded commercial decision and coordinated results. No squad assignment is specified for 00. |
| A · Market Discovery & Intelligence | 01 Emerging Trend Radar, 02 Amazon Market Detective, 03 Keyword Intelligence Analyst, 04 Reader Demand Analyst, 05 Book Format Strategist | Produce the trend brief, marketplace evidence, search intent, reader needs and format strategy used in commercial assessment. |
| B · Commercial Validation | 06 Financial & Profitability Analyst, 07 Opportunity Scoring Analyst, 08 Skeptical Market Auditor | Supply economics, ranking and a separate independent decision. Unresolved critical findings block development. |
| C · Book Creation & Production | 09 Book Concept Architect, 10 Professional Book Creator, 11 Book Design & Production Specialist | On commercial approval, hand off blueprint, original content, and versioned interior, cover and output files. |
| D · Compliance & Quality | 12 KDP Compliance Officer | Independently checks content, metadata, policy, IP and technical specifications. Can block release readiness. |
| E · Launch & Performance | 13 Listing & Launch Strategist, 14 Performance Intelligence Analyst | Prepare truthful listing and launch assets; ingest authorized actuals after publication and record lessons. |

The source gives 00 network-wide accountability and specifies individual dispatch. It supplies no named leaders for squads A–E. A sales-performance review can start with 14 alone. The emerging-niche example selects 01, 03, 02, optionally 04, then 07 and 08 if evidence warrants. The 02–08 deep-dive example is a different task. [M50 L2754–2786, L2816–3155, L3156–3213, L4857]

**Additional identities.** The documentation source identifies a primary Documentation, Knowledge Integrity & Recovery Assurance Agent (suggested ID `documentation-agent`). It gives full duties for five optional specialists in knowledge integrity, client implementation documentation, operations runbooks, disaster recovery assurance, and documentation automation and verification. Four alternatives govern how the capability can be staffed: one specialist, primary with subagents, existing-role extensions, or hybrid. A dedicated documentation or recovery squad is conditional. Project Coordinator, Voice Development, Integration, Testing/QA and Local Business Market Research are protected historical owners. The appendix also protects unnamed specialist categories, squad leaders and subagents. Its prose is evidence that their identities must be preserved if encountered; the actual voice registry is needed to establish identities, counts and membership. [M50 L4937–5018, L5456–5659, L5662–5735, L5800–5839]

**Other domains.** The voice example names 14 *potential* roles. SEO & Content Intelligence, Software Engineering and General Research illustrate further plug-ins for the same operating framework. A small second pack is required to validate portability, and the source explicitly permits a clearly labeled example when the real voice project is unavailable. A working voice installation is a separate source of evidence. [M50 L322–405, L1206–1209, L1342–1346]

## How a book earns its way into production

The radar distinguishes established demand with weak competition, emerging demand, and underserved micro-niches. It records 30-, 60-, 90- and 180-day hypotheses with invalidating signals. Competitive monitoring requires authorized data and an actual scheduler before anyone may claim continuous coverage. Portfolio allocation separately considers validated near-term demand, emerging first-entry opportunities and evergreen catalog opportunities. These two classifications serve different decisions. [M50 L3483–3571, L3653–3672]

| Scoring criterion | Maximum |
|---|---:|
| Verified buyer demand | 25 |
| Competition weakness or market gap | 20 |
| Emerging trend momentum | 20 |
| Buyer urgency and purchase intent | 15 |
| Differentiation potential | 10 |
| Feasibility and compliance | 10 |

Agent 07 records confidence, readiness, risk, durability, maturity, urgency, freshness and remaining validation separately from the 100-point rank. Agent 06 models conservative, base and optimistic economics using explicit assumptions and applicable marketplace costs. A market can score well on novelty and competition but still lack evidence that someone will buy a book. In that case the system can withhold a ranking or development recommendation. Even a strong candidate needs Agent 08’s independent review and a Commander decision before 09 spends production effort. [M50 L2950–3022, L3574–3650, L3675–3693]

The production sequence is reader/product specification, blueprint, original content, editorial review, design, technical validation, independent compliance, listing preparation, then human release. Nonfiction, fiction, children’s books, workbooks, puzzles, coloring books, journals/planners/trackers and reference/professional books have different checks. A puzzle’s solution can be checked deterministically; a dated planner requires date and calendar validation; a print cover needs dimensions, bleed, spine and actual file checks. A technical failure returns to its owner and preserves revision history. Agent 12 can withhold readiness, and the publisher alone authorizes final publication and spending. [M50 L3697–3950]

One consequential ambiguity follows from that sequence. Stage 7 asks Agent 12 to review metadata, then stage 8 assigns Agent 13 to create it. A late change to a title, subtitle or keyword can invalidate earlier evidence. Original order, both owners and the authority boundary are preserved in ISS-08. Linking approval to the exact final artifact version is a proposed resolution for later review. [M50 L3085–3112, L3736–3743, L3901–3950]

After release, Agent 14 analyzes actual sales, royalties, costs, advertising, performance by niche and format, reader feedback and forecast error. It recommends scale, optimize, reposition, maintain or retire and stores validated lessons. Thirteen standard reports A–M, eight publishing dashboard views and the command interface expose evidence and decisions. Reports can disclose a shortage of qualified candidates. They may not invent items to make a “Top 10” look full. [M50 L3132–3152, L3954–4325, L4570–4577]

## Communication, authority and evidence

The core workflow has CREATED and PLANNED states; the publishing task can start PENDING. The documentation source describes a handoff that may start PROPOSED and progress through ACKNOWLEDGED and IN_PROGRESS. A separate integration approval passes through DISCOVERED, PROPOSED, APPROVED_FOR_INSTALL, INSTALLED, AWAITING_AUTHORIZATION, AUTHORIZED and ENABLED, with DISABLED and REJECTED also supported. These are different records with different owners. For example, writing a handoff file proves creation, and only a verified receiver acknowledgment proves receipt was acknowledged. Installing a connector leaves external account access and approved scope to be established. [M50 L477–517, L706–757, L3217–3260, L3357–3406, L5868–5930]

The documentation upgrade specifies a handoff ID, sender, recipient, timestamp with timezone, task, priority, evidence, dependencies, requested action, response, result and closure evidence. The carrier may be supported native delegation, repository records, an existing verified MCP mechanism or authorized external orchestration. Actual discovery and acknowledgment must be demonstrated. Where a documentation discrepancy concerns code, the documentation specialist records evidence and refers the issue to the relevant technical owner. The Project Coordinator routes decisions and dependencies. [M50 L5662–5735, L5842–5930]

The HVAC example illustrates a concrete cross-domain hazard. The market researcher can identify demand for after-hours call intake. Voice Development determines capability and feasibility, Integration checks dependencies, Testing records evidence, Documentation records only the confirmed result, and the Coordinator records decisions and ownership. Only then can market research use the capability in qualification or demonstrations. This is evidence for a reusable feedback mechanism; it does not certify that a particular voice installation supports emergency intake. [M50 L5933–5989]

## Persistence, security and operations

- **Semantic knowledge** goes to the existing Supermemory integration through verified, authorized operations. Global, domain, project and restricted scopes matter. Task-relevant retrieval, evidence dates, limited writes and explicit isolation preserve context across sessions. Credentials and raw secrets are excluded. [M50 L520–571, L2678–2714, L3263–3311]
- **Operational state** belongs in structured storage. SQLite is preferred if the workspace lacks a suitable database. The schema covers tasks, dependencies and attempts, numeric observations, evidence, forecasts and their evaluations, approval scope, manuscripts, artifacts, release state and audit history. Historical forecasts are preserved when observations arrive. [M50 L2715–2732, L4374–4450]
- **Artifacts** are versioned files linked by stable project, opportunity, task and owner IDs. These include research, manuscript and design versions, print/ebook exports, QA, financial scenarios and launch material. Exclusive ownership, controlled merges and recorded handoffs protect shared files. [M50 L2733–2751, L3217–3260, L4451–4462]
- **Automation** is selected per operation. The source asks for comparison of agent execution, core backend, n8n, hybrid and external services. The commercial design distinguishes proposing an action, deciding its authorization, validating and dispatching it, and running it in a constrained worker. Tenant identity comes from trusted context. Schema success by itself establishes no permission. The worker receives only required fields or scoped references. [M50 L8098–8185, L8200–8215, L8298–8332, L8360–8406, L8460–8508]
- **Security and spending** are bounded per action and tenant. Credentials, logs, execution histories, workflow exports, outbound destinations, retention and customer-facing visibility require distinct controls. A module has a versioned contract, validation, controlled activation, revocation and rollback. Cost quotas, dead-letter handling, idempotency, cancellation, bounded retries and kill switches contain failures. A failed external submission or payment calls for reconciliation before retry. [M50 L8229–8294, L8409–8456, L8511–8642, L8679–8728, L9010–9030]
- **Engineering compliance** connects requirement → plan → dependency and critical path → authorized task → implementation → test and acceptance → audit → checkpoint and commit → recovery. It demands a validator, state file, checklist and coverage report. Passing tests or recording a commit alone cannot close a missing requirement. The controller’s live-trading references also appear in these general records and completion checks. [M50 L1492–1597, L1649–1856, L2196–2379, L2566–2603]
- **Documentation and restoration** cover source-of-truth ownership, impact checks, drift correction, docs-as-code, developer onboarding, client acceptance, ops runbooks and escalation. Twenty-two recovery scenarios include simultaneous repository/document loss, provider loss and agent-coordination loss. The 13-stage restoration procedure restores identities, cards, squads, tasks, messages and shared context as well as code and data. Independent emergency instructions, recovery objectives, test evidence and restoration drills are separately required. Having a backup location on record does not establish recoverability. [M50 L5993–6042, L6169–6463, L6466–6711, L6714–7106]

## What an operator would see

The core calls for seven dashboard areas covering command, agents, projects, knowledge, integrations, performance and domains. The publishing views show active versus idle agents, forecast and opportunity evidence, book stages, financial scenarios, catalog performance and pending approvals. A CLI can precede a graphical dashboard. Legacy KDP commands and the universal interface share names such as /AUDIT, /PORTFOLIO and /MEMORY, so the active domain and authorization context must be visible before a command is treated as unambiguous. The source provides both command vocabularies and leaves alias precedence unresolved. [M50 L795–908, L4189–4325]

## Review decisions

| Decision | Recommended interpretation | What accepting it would establish |
|---|---|---|
| Overall architecture | One universal execution framework with KDP as the first complete Domain Pack. Preserve the distinct universal profile, Universal Commander and Publishing Commander source identities. Prefer one accountable dispatcher per workflow; the implementation binding remains open. | Future reconstruction can organize around the core and KDP without inventing another permanent set of 15 workers. |
| Invo and trading | Preserve the complete controller. Apply its general engineering rules across the project. Keep Invo, strategy lab, paper/live trading, market-data and order-readiness obligations available for a conditional trading pack. | KDP can progress on its own release evidence while the original trading requirements remain traceable. An alternative is to retain them solely as historical material. |
| Voice material | Preserve the full upgrade. Apply shared documentation, knowledge, evidence, handoff, operations and recovery duties across relevant packs. Bind call handling, emergency intake, telephony, calendar/CRM integration and test-call criteria to voice projects. | The publishing pack inherits recovery and documentation obligations without acquiring a requirement to provision a telephone number. |

Other issues are recorded with options and evidence in the issue register. These include the incomplete controller sentence, ambiguous final metadata review, conditional documentation staffing, retry and fallback scope, real runtime evidence, and deployment/licensing choices. They can remain open through the understanding review. No approved canonical specification, model calibration, step count or runnable prompt package exists at this stage.


## Source preservation and reading the records

The historical master contains **295,275 bytes and 9,221 physical lines**, including blank lines. Its SHA-256 digest is `ac7f7762ac268a8506cc81637db361944e65a69047502341d01c2e5a3619ffd0`. All three source files are preserved byte for byte in the evidence package. The audit compares the master with 7,480 ordered word tokens from UAN and 25,870 from KDP. Both sequences match; the original Markdown remains authoritative evidence of its own punctuation and formatting. For example, the original scoring table has two columns, while the master places each criterion and point value on successive lines. An imported manifest also includes private-use characters at its code boundaries.

The source-block ledger partitions the entire historical master. Each block and physical line has a byte range and checksum. The requirements index retains verbatim source occurrences with stable IDs, source context, and links to the historical specification, business or operating component, identified relationships and potential conflicts. Clause spans retain their governing sentences. The curated requirement families connect major obligations to constraints, owners and original verification groups. The duplicate register preserves every repeated occurrence, and the semantic overlap register explains why closely related passages can impose different obligations.

**Verification scope.** Exact byte coverage and source references were checked mechanically. A line, text occurrence, clause span or relationship record is not a count of unique product requirements or deployed agents. The occurrence-level force labels are indexing aids and need to be read with their governing passages. Canonical dispositions, scope-changing interpretations and final implementation traceability require the subsequent stages. Gate 1 awaits the owner's understanding review.
