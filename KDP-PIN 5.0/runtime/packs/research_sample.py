from ..contracts import obj
from ..plan import Step


def brief_review(parameters, _artifacts, _evidence):
    obj(parameters, "parameters")
    return (
        Step("review-brief", "coordination", "Review the scoped synthetic brief and identify evidence gaps.",
             "research_sample.coordinator"),
    ), {"scope": "Synthetic example only; no external release."}


RECIPES = {"brief-review": brief_review}
