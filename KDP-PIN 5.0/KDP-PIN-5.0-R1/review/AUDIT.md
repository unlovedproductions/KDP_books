# Preservation and validation audit · R1

| Dimension | Result verified in this package |
|---|---|
| Original preservation | All three original Markdown sources are included as byte-identical snapshots. |
| Historical master coverage | 9,221 of 9,221 physical lines and 295,275 of 295,275 bytes recovered from the reconstructed master alone using the crosswalk. SHA-256 `ac7f7762ac268a8506cc81637db361944e65a69047502341d01c2e5a3619ffd0`. |
| Canonical structure | 21 topical chapters, 214 source passages, exact-text forward and reverse maps. Each historical line has a canonical line and byte address. |
| Inventory and extraction | Every non-layout source line is indexed. All 8,245 Stage 1 text occurrences are retained with exact source strings; these entries include headings, examples and context as well as requirements. 1,422 further coordinated-text spans retain their governing sentences. Neither count is presented as the number of unique functional requirements. |
| Disposition | 8,245/8,245 occurrence IDs mapped to a disposition, scope, exact wording and destination. Conditional and illustrative content is retained. One unfinished sentence remains unresolved. |
| Applicability | Shared requirements and domain-specific constraints are recoverable with the original triggering conditions. The five approved changes have distinct authority records. No original material was deleted, silently superseded, or consolidated into an abbreviated replacement. No single independent denominator exists for all semantically distinct active requirements. |
| Agent identity | 94 role/participant records across all categories, including 15 named KDP agents. Each KDP role has a definition and supplemental references. Only KDP 01–14 have squad membership. |
| Squad coverage | Five named publishing squads with 5/3/3/1/2 specialists respectively. Two additional registry records document conditional or unnamed organizational groupings from the voice source. |
| Architecture and relationships | 1,234 component/workflow/source index records and 358 relationship records, including ordered procedure entries and 3 new owner-decision links. All link to canonical passages. Eighteen documented contract families cover these relationships; entries distinguish procedural ordering, logical membership and actual transfers. |
| Logical validation | 22 source-linked walkthroughs, 11 gap and proposal records, 17 historical issue dispositions and an explicit critical-review record. Positive and negative paths include the five owner decisions. |
| Implementation | No live publication, deployment, expenditure, runtime invocation, account access, tenant-isolation test or actual restore was used as evidence. The specification is awaiting owner approval before calibration. |

Digest of the reconstructed master: `451db3f45a9a2ffdf7b172afc75da6a7a88c6a70c3c31b3fe1d447c683154ea9`.

Checking byte coverage proves that original source text survived. It does not certify the semantics of every possible combination of requirements or establish runtime safety. Review assumptions and unresolved deployment choices appear in the gap register. File digests can be checked with `python3 verify.py` from the extracted folder. The script reads the delivered files and performs its comparison in memory.
