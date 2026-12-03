# KDP-PIN 5.0 · Universal Multi-Agent System · Implementation-Readiness & Architecture-Conformance Audit

**Audit date:** 2026-12-03  
**Auditor role:** Repository assessment engineer (read-only pass; artifact generation in Agent mode)  
**Governing baseline:** KDP-PIN 5.0 R1 (owner-approved; not reopened)  
**Owner constraints:** $20 Cursor subscription; no additional paid APIs; Documentation + Recovery agents mandatory per Domain Pack; KDP agents 00–14 and five squads preserved.

---

## Executive summary

| Area | Verdict |
|------|---------|
| R1 specification | Available in Trash copy; **missing** at canonical workspace path (restored by this artifact save) |
| KDP Domain Pack runtime | **Not implemented** (agents 00–14 / squads spec-only) |
| Universal core runtime | **Partial** — repo-bus UAN in demo agent, VOICE-AIN only |
| Documentation Agent | **Present** in VOICE-AIN (`documentation` / 70) |
| Recovery Agent (mandatory, separate) | **Missing** as distinct identity (merged into doc + coordinator route) |
| Terminal verification during audit | **NOT RUN** (sandbox unavailable) |

---

## 1. Audit scope and materials actually inspected

### Owner-confirmed decisions

1. KDP-PIN 5.0 R1 is the governing specification.  
2. Every Domain Pack must include **both** a Documentation Agent and a Recovery Agent.  
3. KDP publishing agents 00–14 and five squads remain intact.  
4. Implementation must use the owner’s **$20 Cursor subscription** (included models only).  
5. No additional paid APIs, subscriptions, overages, or paid fallbacks.  
6. Inspection and planning only during the read-only audit.

### Materials table

| Material | Path | Status |
|----------|------|--------|
| Cursor workspace root | `/home/unloved/KDP_books/KDP-PIN 5.0` | Was **0 files** during audit; this report restores markdown/PDF here |
| R1 baseline (stated path) | `KDP-PIN-5.0-R1/` under workspace | **NOT FOUND** at audit time |
| R1 substitute | Trash: `KDP-PIN-5.0-Reconstruction-and-Validation (Copy 1)/KDP-PIN-5.0-R1/` | Complete R1 layout |
| Calibration fixture | `/home/unloved/agent-capability-tests/kdp-stage4-A2-oysfo0b_/` | Disposable trial |
| Calibration (Trash) | `KDP-PIN-Stage-4-Cursor-Calibration/`, `KDP-PIN-Stage-4/` | Partial kits |
| Calibration 2nd round (Downloads) | `KDP-PIN-Stage-4-Cursor-Calibration2ndround/` | No `trial/` subfolder |
| Live UAN implementation | `/home/unloved/local-bussinesses/booking agents/demo agent/` | Repo-bus UAN + VOICE-AIN |
| Parent book repo | `/home/unloved/KDP_books/` | Book production scripts only |
| Multi-agent chat workspace | `/home/unloved/Documents/ChatGPT/multi-agent system` | Empty |
| Cursor transcripts | `agent-transcripts/` under KDP-PIN 5.0 project | Historical evidence |
| Cursor checkpoints | `globalStorage/.../checkpoints/` | Git `KDP_books`, branch `book2-avoidance-spec`, commit `af8710a4…` |

**Evidence labels:** DOCUMENTED REQUIREMENT · OWNER-CONFIRMED DECISION · OBSERVED IMPLEMENTATION · HISTORICAL EVIDENCE · PROPOSAL · UNKNOWN

---

## 2. Repository root, branch, commit, and file state

| Item | Finding |
|------|---------|
| Intended workspace | `/home/unloved/KDP_books/KDP-PIN 5.0` — **empty at audit** |
| Actual UAN app root (evidence) | `/home/unloved/local-bussinesses/booking agents/demo agent/` |
| Git branch/commit (historical) | `book2-avoidance-spec` @ `af8710a4…` (checkpoint metadata only) |
| Git status / dirty state | **NOT RUN** (sandbox unavailable during audit) |

Manual commands when terminal works:

```bash
git -C "/home/unloved/KDP_books" status -sb
git -C "/home/unloved/KDP_books" rev-parse HEAD
git -C "/home/unloved/local-bussinesses/booking agents/demo agent" status -sb
```

---

## 3. Approved R1 requirements and source conformance

- **OWNER-CONFIRMED:** R1 approved **2026-12-01**; A03 = full documentation procedure inherited by every Domain Pack.  
- Trash copy `START_HERE.md`: approved wording; no stale “awaiting approval” labels.  
- **15 KDP roles** `KDP.00`–`KDP.14` in `registers/roles.tsv`.  
- **Five squads** A–E in `registers/squads.tsv`.  
- **Scoring weights 25/20/20/15/10/10** in reconstructed master (P2969).  
- **A04:** Agent 12 recheck on changed listing metadata.  
- **Owner vs R1:** R1 primary doc role combines “Documentation, Knowledge Integrity & Recovery Assurance” (`DOC.role.1`). Owner requires **two agents** per pack — implementation gap.  
- **G10 (preserved):** Truncated controller “functionin”; safeguard item #6 without context — do not reconstruct.

---

## 4. Existing architecture and actual execution flow

### Implemented stack (VOICE-AIN)

- Python 3 stdlib CLI: `coordination/scripts/coord.py`  
- JSON schemas, YAML workflows, markdown agent cards  
- Optional Ollama: QA judge for `retell-pet-grooming-qa`  
- Supermemory: documented; not reinstalled per `AGENTS.md`  
- **Execution:** `repo_bus_primary_cursor_task_secondary` — supervised handoff, not independent parallel agents  

### Six planes vs demo agent

| Plane | Status |
|-------|--------|
| Control | PARTIAL — `coordinator` + `plan` |
| Execution | PARTIAL — tasks/attempts; no auto session spawn |
| Knowledge | PARTIAL — shared-context + Supermemory metadata |
| Domain | PARTIAL — VOICE-AIN only |
| Security/governance | PARTIAL — approvals documented; ERPNext live blocked |
| Operations | PARTIAL — `status`, `plan`, `task`, `handoff` |

Source: `docs/uan/architecture-gap-analysis.md`

### Trace: VOICE-AIN (only implemented path)

1. Input: `coord.py plan --objective "..."`  
2. Domain: fixed `voice_agent_network` — **A05 multi-domain resolution not implemented**  
3. Routing: `capability_routes` keyword match; default voice + testing  
4. Commander: `coordinator` (00)  
5. Concurrency: default **3** (`uan.json`, `UAN_MAX_CONCURRENT`)  
6. Authorization: human/session; integration registry  
7. Execution: JSON tasks; **file creation does not imply agent activation**  
8. Persistence: `tasks/records/`, messages, handoffs  
9. Reporting: CLI JSON, verification docs  

`cmd_plan` docstring: *Agent 00 planning — deterministic capability routing. Does not execute agents.*  
Sets `auto_starts_sessions: False`, `cursor_task: same-session secondary only`.

**KDP path (00–14, 08, 12, publisher):** specification only — no KDP domain directory, agents, or gates in code.

### Calibration fixture

`registry.py` returns only `{"pack": name}`; tests expect `documentation` field — failing per `result-A.json`.

---

## 5. Documentation Agent coverage across Domain Packs

| Pack | Documentation agent |
|------|---------------------|
| VOICE-AIN | `documentation` (70) — registered |
| KDP-PIN | **Missing pack** |
| Calibration `research` | Fixture only |

VOICE-AIN: responsibilities in `coordination/agents/documentation.md`; activation via `documentation_impact.yaml` and plan triggers. **Gap vs owner:** recovery duties in the same role.

---

## 6. Recovery Agent coverage across Domain Packs

**OWNER-CONFIRMED:** Recovery Agent mandatory per pack — not optional.

| Pack | Recovery identity |
|------|-------------------|
| VOICE-AIN | **None separate** — `capability_routes.recovery` → `["documentation", "coordinator"]` |
| KDP-PIN | N/A |
| Calibration | N/A |

**Critical gap:** No `recovery` in `KNOWN_AGENTS` or `domain.yaml` `agent_ids`. Does not satisfy owner’s two-agent rule. DR export blocked pending `DR_EXPORT_DIR` (honest BLOCKED).

### Critical gap record

| Field | Value |
|-------|-------|
| Requirement | Standalone Recovery Agent per Domain Pack |
| Evidence | `registry.md`, `uan.json`, `domain.yaml` |
| Deviation | Combined doc + capability route |
| Consequence | Cannot pass mandatory dual-agent audit |
| Smallest correction | Register `recovery` with role card, schemas, pack manifest (do not renumber KDP 00–14) |
| Acceptance | `coord.py register` lists doc + recovery; each pack documents both |

---

## 7. Cursor capabilities and subscription constraints

| Item | Audit session |
|------|----------------|
| Mode | Ask (read-only for audit) |
| Terminal | Failed — Linux sandbox backend unavailable |
| Subscription usage / overage | **UNKNOWN** |
| R1 calibration target name | `qwen3-coder-agent:16k` (documented; not verified loaded) |

1. **Development** — Cursor IDE; subscription models only.  
2. **KDP operations** — not implemented.  
3. **Programmatic** — `coord.py` only; not a Cursor model API.

Supervised Cursor task-handoff = same-session secondary dispatch, **not** independent parallel execution.

---

## 8. Ollama migration surface

| Reference | Classification |
|-----------|----------------|
| `qwen3-coder-agent:16k` in R1 START_HERE | Calibration target |
| Ollama QA judge | Voice QA optional runtime |
| `coord.py` / repo bus | Reusable without Ollama |
| Calibration `registry.py` | Calibration-only |

No KDP orchestration → Ollama wiring found.

---

## 9. Verification results

| Check | Result |
|-------|--------|
| `python3 -B ".../KDP-PIN-5.0-R1/verify.py"` | **NOT RUN** (audit) |
| `python3 -B -m unittest -v test_registry` | **NOT RUN** (audit) |
| `verify.py` (inspected) | Read-only SHA + in-memory reconstruction |
| `result-A.json` | `all_checks_passed: false` |
| `test_coord.py` | **NOT RUN** (audit) |

Historical (unreconfirmed): “214 passages, 295,275 bytes”; round-2 unittest passes.

---

## 10. Prioritized gaps and next bounded step

| ID | Class | Summary |
|----|-------|---------|
| G-LOC-01 | Critical | Canonical workspace was empty |
| G-KDP-01 | Critical | No KDP pack; agents 00–14 not in runtime |
| G-AGT-01 | Critical | No standalone Recovery Agent |
| G-AGT-02 | Required | R1 pack doc index not manifest-bound |
| G-ARCH-01 | Required | A05 active-domain resolution missing |
| G-ARCH-02 | Required | Six planes partial |
| G-PUB-01 | Required | Agents 08/12/publisher gates spec-only |
| G-CAL-01 | Required | Calibration registry incomplete |
| G-OPS-01 | Recommended | R1 G04–G08 deployment gaps |
| G-HIST-01 | Future | Ollama as KDP runtime (proposal) |

### Next bounded step

1. Restore R1 + calibration `trial/` to `/home/unloved/KDP_books/KDP-PIN 5.0`.  
2. Run `verify.py` and `unittest test_registry` per trial directory.  
3. Decide implementation root: demo agent vs KDP_books.  
4. Plan KDP pack + explicit Documentation and Recovery registrations.  
5. Stop if verify fails.

---

## Appendix A — Tools and scripts usage (audit)

### A.1 Cursor / agent tools invoked

| Tool | Purpose | Outcome |
|------|---------|---------|
| Glob | Find R1, calibration, demo agent files | Workspace empty; R1 in Trash |
| Grep | Documentation/Recovery, KDP roles, Ollama | Matches in Trash R1 and demo agent |
| Read | Specs, coord.py, configs, tests | Success on accessible paths |
| Shell (audit) | Git status | **Failed** — sandbox unavailable |
| Supermemory | Prior KDP context | Read-injected; no write |

**Not used:** Subagents, edits, MCP writes, `.env`, calibration grade/pressure, verify.py execution.

### A.2 Scripts referenced

**R1 `verify.py`:**

```python
"""Verify packaged file digests and recover the historical master in memory."""
import csv
import hashlib
from pathlib import Path
root = Path(__file__).resolve().parent
for line in (root / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit("Digest mismatch: " + name)
master_name = "KDP-PIN-5.0-RECONSTRUCTED-MASTER-SYSTEM-SPECIFICATION.md"
current = (root / master_name).read_bytes()
original = (root / "sources" / "KDP-PIN-5.0-UNIFIED-MASTER-SYSTEM-PROMPT.md").read_bytes()
with (root / "trace" / "source_map.tsv").open(newline="") as fp:
    blocks = sorted(csv.DictReader(fp, delimiter="\t"), key=lambda row: int(row["source_first_byte"]))
restored = bytearray()
for row in blocks:
    part = current[int(row["canonical_first_byte"]):int(row["canonical_end_byte_exclusive"])]
    if len(restored) != int(row["source_first_byte"]) or hashlib.sha256(part).hexdigest() != row["source_sha256"]:
        raise SystemExit("Invalid passage: " + row["passage"])
    restored.extend(part)
if restored != original:
    raise SystemExit("Reconstruction differs from the supplied source.")
print(f"Verified all file digests and {len(blocks)} passages. Recovered {len(original):,} identical source bytes.")
```

**Manual verification:**

```bash
python3 -B "/home/unloved/KDP_books/KDP-PIN 5.0/KDP-PIN-5.0-R1/verify.py"
cd "/home/unloved/agent-capability-tests/kdp-stage4-A2-oysfo0b_/trial"
python3 -B -m unittest -v test_registry
cd "/home/unloved/local-bussinesses/booking agents/demo agent"
python3 coordination/scripts/coord.py register
python3 coordination/scripts/coord.py plan --objective "documentation recovery audit"
python3 -m unittest coordination/scripts/test_coord.py
python3 scripts/documentation/check_docs.py
```

### A.3 Key excerpts

**Calibration `registry.py` (fixture):**

```python
def describe(pack):
    """Return the operator view of the pack contract."""
    return {"pack": pack["name"]}
```

**Calibration test expectation:**

```python
self.assertEqual(describe(pack), {"pack": "research", "documentation": "docs/research.md"})
```

**`result-A.json`:** `all_checks_passed: false`; failed: contract_tests, guide, checkpoint, file_scope.

---

## Appendix B — Audit closure

| Item | Value |
|------|-------|
| Files changed (audit) | None |
| Files changed (artifact) | This `.md` and `.pdf` |
| Checks run (audit) | None (terminal blocked) |
| Unverified | Git state, live digests, Cursor billing, Ollama load, KDP publish flow |
| Recommended next step | Restore R1 → verify.py → choose core host → plan KDP pack + dual service agents |

---

*Generated from the 2026-12-03 read-only implementation-readiness audit.*