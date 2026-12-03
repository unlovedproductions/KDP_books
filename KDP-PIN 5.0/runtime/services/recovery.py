DEFINITION = {
    "id": "local.recovery",
    "contract_version": 1,
    "checkpoint": "Record domain, checkpoint ID and time, task state, confirmed actions, pending or uncertain actions, and evidence references.",
    "last_known_good": "Reference the exact validated revision, artifact digest and verification evidence; prove the reference is accessible and applicable.",
    "safe_resumption": "Resume only from verified state with sufficient evidence, reconciled actions, prerequisites satisfied, and currently valid authorization.",
    "blocked_resumption": "Report missing, stale, contradictory or uncertain evidence, unavailable known-good references and absent authorization as explicit blockers.",
    "uncertain_actions": "Reconcile a prior action against authoritative state before proceeding; if its outcome cannot be established, leave it blocked.",
    "restrictions": (
        "Do not recreate revoked permissions or infer publication or spend approval.",
        "Do not perform destructive restoration or blindly repeat uncertain actions.",
    ),
}
