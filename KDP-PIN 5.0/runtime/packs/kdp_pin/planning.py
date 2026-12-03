from ...contracts import ContractError, array, digest, ident, keyed, obj, text
from ...plan import Step


def market_discovery(parameters, _artifacts, _evidence):
    obj(parameters, "parameters")
    return (
        Step("market-competition", "specialist", "Assess comparable books, competition and market gaps.", "KDP.02"),
        Step("reader-demand", "specialist", "Assess reader intent and demand signals for the scoped market.", "KDP.04"),
    ), {"source_refs": ["R1:chapter-07", "R1:P2763", "R1:P3156"], "scope": "Discovery only; no commercial gate or production."}


def _fields(value, name):
    if not isinstance(value, dict) or len(value) > 64:
        raise ContractError(f"{name} must map at most 64 in-scope field IDs to nonblank values")
    return {ident(key, name): text(field, name, 8192) for key, field in value.items()}


def listing_change(parameters, artifacts, evidence):
    obj(parameters, "parameters", ("artifact_id", "previous_fields", "proposed_fields", "prior_reviews"))
    listing = next((a for a in artifacts if a.id == ident(parameters["artifact_id"], "artifact_id")), None)
    if listing is None:
        raise ContractError("listing artifact_id must name the proposed artifact in artifacts")
    before = _fields(parameters["previous_fields"], "previous_fields")
    after = _fields(parameters["proposed_fields"], "proposed_fields")
    if not (before or after):
        raise ContractError("listing-change requires at least one in-scope field")
    reviews = []
    evidence_ids = {e.id for e in evidence}
    for review in array(parameters["prior_reviews"], "prior_reviews"):
        obj(review, "prior review", ("field", "value", "artifact_id", "revision", "artifact_sha256", "evidence_id"))
        name = ident(review["field"], "prior review field")
        if name not in before:
            raise ContractError(f"prior review field {name} has no previous field value")
        ident(review["artifact_id"], "prior review artifact_id")
        digest(review["artifact_sha256"], "prior review artifact_sha256")
        text(review["revision"], "prior review revision", 128)
        text(review["value"], "prior review value", 8192)
        if ident(review["evidence_id"], "prior review evidence_id") not in evidence_ids:
            raise ContractError(f"prior review for {name} references undeclared evidence")
        reviews.append(review)
    prior = keyed(reviews, lambda review: review["field"], "prior reviews")
    dispositions = {}
    for name in sorted(before.keys() | after.keys()):
        record = prior.get(name, {})
        if name not in before:
            disposition = "first-review"
        elif name not in after or before[name] != after[name]:
            disposition = "recheck-removed" if name not in after else "recheck-changed"
        elif (record.get("artifact_id"), record.get("revision"), record.get("artifact_sha256"), record.get("value")) == (
            listing.id, listing.revision, listing.sha256, after[name],
        ):
            disposition = "carry-forward-candidate"
        else:
            disposition = "review-current-revision"
        dispositions[name] = {"disposition": disposition, "supplied_prior_evidence_id": record.get("evidence_id")}
    return (
        Step("prepare-listing", "specialist", "Prepare the proposed listing revision and field-level change record.", "KDP.13"),
        Step("independent-review", "specialist",
             "Independently recheck changed and removed fields, review new fields, and verify any carry-forward evidence.",
             "KDP.12", ("prepare-listing",), required_result="passed"),
        Step("human-release-approval", "human-gate", "The human publisher decides on the exact release after required review.",
             depends_on=("independent-review",), required_result="approved"),
        Step("protected-release", "protected-action", "Record the release prerequisite only; this plan grants no publication authority.",
             depends_on=("human-release-approval",), authorization_requirement="publisher-release-approval"),
    ), {
        "source_refs": ["R1:A04", "R1:P3740", "R1:P3742", "R1:P3929"],
        "field_review": dispositions,
        "release_blockers": ["independent review unresolved", "human release approval missing"],
        "other_qa": "Other applicable QA and release checks still apply; this example does not model or clear them.",
    }


RECIPES = {"market-discovery": market_discovery, "listing-change-review": listing_change}
