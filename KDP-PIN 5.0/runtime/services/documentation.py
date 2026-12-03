DEFINITION = {
    "id": "local.documentation",
    "contract_version": 1,
    "index": "Inventory domain documents with path, named owner, authoritative source, revision, and review status.",
    "evidence": "Reference the exact source revision and verification artifacts; mark missing or unverified evidence.",
    "change_impact": "Identify affected documents, owners, dependencies and claims; record required updates or a no-impact rationale.",
    "handoff": "Record sender, named recipient, scope, revision, evidence, requested action and acknowledgment; close only with evidence or report a blocker.",
    "scope": "Only authorized documentation in the bound domain, respecting file and technical ownership.",
    "restrictions": (
        "Do not change application behavior, architecture, credentials or other domains.",
        "Do not override technical owners, perform deployment or publication, or claim unverified execution.",
    ),
}
