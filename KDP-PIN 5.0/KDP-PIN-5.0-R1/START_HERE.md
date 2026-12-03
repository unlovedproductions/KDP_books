# KDP-PIN 5.0 · Reconstruction and architecture review

**R1 is ready for owner review.** The full master applies the five approved decisions. Open the master for requirements, the model for system behavior, and the walkthroughs for what should happen when a decision, dependency or external action fails.

| Read | Contents |
|---|---|
| [Reconstructed master](KDP-PIN-5.0-RECONSTRUCTED-MASTER-SYSTEM-SPECIFICATION.md) | Standalone authoritative candidate with the complete original wording rearranged by architectural subject. |
| [Architecture model](review/ARCHITECTURE_MODEL.md) and [worked cases](review/WALKTHROUGHS.md) | Roles and six planes, publishing gates, tenant boundary, storage, handoffs, commands and failure recovery. |
| [Preservation audit](review/AUDIT.md) and [critical review](review/CRITICAL_REVIEW.md) | What was checked, what changed after review, and what must be verified in a real environment. |
| [Authorized changes](trace/authorized_changes.tsv) and [issue resolutions](trace/conflicts_and_open_decisions.tsv) | The five owner decisions, the 17 historical issues and their present disposition. |
| [Gaps and proposals](review/gaps_and_proposals.tsv) | Technical details left for explicit implementation choices or later evidence. These entries confer no production authority. |
| [Roles](registers/roles.tsv), [squads](registers/squads.tsv), [components and packs](registers/components_workflows_and_contracts.tsv) and [authority](registers/authority.tsv) | Verbatim role definitions, original memberships, capabilities and permissions, with canonical references. |
| [Relationships and dependencies](registers/relationships.tsv), [interface contracts](registers/interface_contracts.tsv) and [contract bindings](registers/relationship_contract_index.tsv) | Sender, receiver, dispatch and acknowledgment conditions, ownership, error paths and proposed or unspecified wire details. |
| [Requirement families](registers/requirement_families.tsv), [dispositions](trace/requirement_dispositions.tsv) and [clause spans](trace/clause_dispositions.tsv) | Browse by subject or trace a specific occurrence. The force and scope fields must be read with the governing source. |
| [Source map](trace/source_map.tsv) and [line map](trace/line_map.tsv) | Trace from the historical master to the reconstructed passage, line or byte offset and back. |
| [Exact repetitions](trace/exact_repetitions.tsv) and [semantic overlaps](registers/semantic_overlaps.tsv) | Repeated text remains present at every original occurrence. Distinct conditions and authorities remain separately traceable. |
| [System understanding report from Stage 1](review/STAGE_1_HISTORICAL_REVIEW.md) | Historical context and original pre-decision questions. The current resolutions above control this candidate. |

**Review checkpoint.** Confirm this reconstructed operating specification as the baseline before testing the practical capabilities of qwen3-coder-agent:16k in Cursor. A baseline approval does not grant tool installation, spending, external access or publication permission. The future implementation step count and prompt sequence follow calibration and a later roadmap decision.

**Recovery.** The original sources and their SHA-256 registry are in `sources/` and `trace/sources.tsv`. The historical master is M50. Passage identifiers beginning with P refer to labeled sections in the reconstructed master. Text indexes are UTF-8 tab-separated files with quoted multiline fields. Use a spreadsheet or CSV-aware parser. Source and canonical line intervals are inclusive; byte offsets are zero-based with an exclusive end. To check every delivered file and reconstruct the original master in memory, run `python3 verify.py`.
