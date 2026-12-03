# Architecture validation · R1

This is a logical review of the reconstructed requirements. A node represents a responsibility or data store. An arrow represents a permitted transfer, an approval dependency or a return path specified in the accompanying contract. It does not imply a separate process, live connection or standing permission.

## From a request to a deliverable

```mermaid
flowchart TD
  U["User and command interface"] --> R{"Target resolved?"}
  R -->|Ambiguous| U
  R -->|Yes| C["One accountable workflow Commander"]
  C --> K["Pack and capability registry"]
  K --> T["Task graph and selected specialists"]
  C --> B["Scoped knowledge and prior work"]
  B --> T
  T --> P{"Tools and action authorized?"}
  P -->|No| H["Human approval or blocked task"]
  P -->|Yes| E["Bounded execution and evidence"]
  E --> Q{"Required gates passed?"}
  Q -->|Revise| T
  Q -->|Yes| O["Approved output and recorded state"]
```

A01 and A05 govern routing. The control plane interprets requests and decides which individually registered agents to activate. The domain plane supplies role instructions, quality rules and contracts. Governance controls action boundaries, execution owns bounded attempts, the knowledge plane supplies scoped references, and operations exposes state and approvals. Where no **new** approval is required, work may proceed under an existing valid grant. A refusal leaves dependent work blocked and permits unrelated authorized work. Sources M50 L103–200, L438–517, L706–757, L995–1077 and L3156–3260. See I01–I06.

## Publishing release and return paths

```mermaid
flowchart TD
  E["Demand evidence and economics"] --> S{"Independent 08 review and Commander gate"}
  S -->|Reject or research| B["Record decision and evidence needed"]
  S -->|Eligible| W["09 blueprint, 10 manuscript, editorial review, 11 files"]
  W --> Q{"Format, file and independent 12 checks"}
  Q -->|Critical failure| W
  Q -->|Ready to prepare listing| L["13 prepares final listing"]
  L --> M{"Changed or newly added metadata?"}
  M -->|Yes| A["12 reviews affected fields"]
  A -->|Issue| L
  A -->|Clear| H["Publisher release decision"]
  M -->|No, existing review current| H
  H -->|Approved release| F["Authorized publication and later actuals"]
  F --> V["14 evaluates forecasts and records lessons"]
```

The production node includes the complete nine-stage workflow described in the master. Agent 08 can block development before drafting begins. Agent 12 can block release readiness later. Changing or removing a reviewed field requires A04's recheck. New applicable metadata needs a first review under the original requirements. Unchanged reviewed fields retain their evidence. The publisher authorizes the specific final action, including any separately approved spending. Source M50 L2950–3152, L3675–3950. See I07–I10.

## Data, tools and tenant boundaries

```mermaid
flowchart TD
  A["Agent proposes an action"] --> G{"Trusted identity, tenant, scope and data policy"}
  G -->|Denied| D["Stop and record decision"]
  G -->|Sensitive action| H["Scoped human decision"]
  H --> V["Execution gateway revalidates"]
  G -->|Existing valid permission| V
  V --> W["Approved module and constrained worker"]
  W --> X["Permitted destination"]
  W --> O["Validated result and redacted evidence"]
  O --> R["Authorized project records"]
```

| Data or control | Producer and consumer | Boundary to preserve |
|---|---|---|
| Semantic lessons | Agents and scoped memory adapter | Verify relevance, freshness and project boundaries. Use the safer isolation fallback if filtering cannot be verified. |
| Operational state | Commander, executor and operational database | Separate numerical observations and status from original semantic findings. Link using project, opportunity, task and workflow IDs. |
| Published or staged files | Producing agent, artifact store and downstream verifier | Own, version and validate actual files; prevent uncontrolled concurrent writes. |
| Evidence | Authorized source or importer, registry, reviewer | Keep timestamps, provenance, contradictions and uncertainty. Preserve original forecasts. |
| Account connection | Requesting workflow, human and connector registry | Installation, account grant and enablement are separate. Enforce at execution under approved scope. |
| Automation input/output | Policy service, gateway, restricted worker and recipient | Bind execution to trusted tenancy, approved capability, appropriate data class and destinations. Retain minimal safe telemetry. |
| Recovery state | Protected independent source, authorized operator and tester | Recover both data and coordination state. A valid archive alone cannot establish service restoration. |

The three stores and their evidence links are specified at M50 L520–602, L2695–2751 and L4374–4454. Security, operational retention and isolation are at L8098–8456, L8557–8602 and L8679–8728. See I05, I06, I13–I16.

## Different records have different completion conditions

| Record | Event that matters | Evidence an adjacent component needs |
|---|---|---|
| Workflow | Dependencies and relevant gates are satisfied and the workflow reaches a terminal outcome | Graph, owner, execution history, output references and failures. |
| Task | The assigned role provides a validated result or explicit failure/cancellation | Task/agent IDs, evidence, confidence, risks, completion state and downstream needs. |
| Handoff | The receiver acknowledges; the assigned work later closes with evidence | Sender, recipient, zoned timestamp, request, result and resolution. Delivery, acknowledgment and successful resolution are distinct events. |
| Integration | The approved and authorized connector enters ENABLED within the granted scope | Action reference, human decision and current permissions. |
| Book | Commercial eligibility precedes production; quality/compliance readiness precedes human release | Recorded decision by 00 after 08, artifact and listing review by 12, and the publisher's action-specific permission. |
| Recovery | A test demonstrates restored assets and operational function | Identifiable backup, verified integrity, isolated restoration and recorded functional checks. |
| Engineering requirement | Evidence meets the applicable acceptance, test, checkpoint, commit and validator obligations | Requirement and task IDs, scope, results and verifiable next state. |

Source M50 L477–517, L706–757, L2196–2256, L3217–3260, L3376–3389, L5904–5915 and L7050–7106. The relationship table records individual source-defined procedure ordering separately from dispatch, data dependencies and approvals. Sequence within one historical procedure does not create a new prerequisite for an unrelated domain.

## Reading the validation records

The walkthroughs identify entry conditions, participating roles, ordering, data handoffs, expected outcomes, failure branches and evidence. Each one links to a contract covering states, ownership, authorization, validation, retries and recovery. For a scenario that never attempts an external action, approval remains an existing boundary and the scenario does not imply a new permission. A timeout value, endpoint or operator identity is a deployment detail when the source leaves it open.

The role register includes every original definition, shared instruction, literal-name index and supplementary publishing source locations. The squad register retains the five KDP groups, their actual membership and the conditional documentation grouping. The component register includes the six planes, five named pack descriptions, the manifest template, workflows, interfaces, tests and commands. The authority register lists actors with positive authority and its boundaries. “Who supervises this squad?” has an answer only where the source names one.
