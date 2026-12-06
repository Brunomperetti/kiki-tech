"""Opt-in, exact synthetic routes for commercial acceptance; never production."""
import re

IDS = r"(?:91040(?:0[01][0-9]|020|09[1-3])|7518949)"
# The chosen twenty IDs are 9104001 through 9104020; 9104000 is excluded.
EXACT_IDS = frozenset(str(9104000 + n) for n in range(1, 21)) | {
    "9104091", "9104092", "9104093", "7518949",
    # Explicit synthetic identities for the authentic-export reconstruction.
    "9204149",
}
ROOT = "/api/ecomm-app/workspace/"


def route_allowed(method, path):
    if method == "GET" and path == ROOT + "commercial-flow/research-options":
        return True
    if method in {"GET", "POST"} and re.fullmatch(ROOT + r"commercial-flow(?:/[a-f0-9-]{36}(?:/(?:cards(?:/approve)?|documents/[0-9]{1,12}|copy|source-access(?:/batch)?|source-inventory|research-pilot-stage|research-revalidate/[0-9]{1,12}|resources/[0-9]{1,12}(?:/(?:add|rights|preview))?|review|source-review|facts-review|media-review|control/(?:pause|resume|step|recover|proposals|dispatch)|sends/(?:preview|confirm)|(?:link|channel-read|categories)/[0-9]{1,12}))?)?", path):
        return True
    if method == "POST" and path == ROOT + "channels/tn/submissions/options/refresh":
        return True
    if method == "GET" and path == ROOT + "channels/tn/submissions/options/current":
        return True
    if method == "GET" and re.fullmatch(ROOT + r"channels/tn/submissions(?:/[1-9][0-9]*)?", path):
        return True
    if method == "POST" and (path == ROOT + "channels/tn/submissions/preview" or re.fullmatch(ROOT + r"channels/tn/submissions/[1-9][0-9]*/send", path)):
        return True
    if method == "GET" and path == ROOT + "channels/ml/validations":
        return True
    if method == "POST" and (path == ROOT + "channels/ml/validations/preview" or re.fullmatch(ROOT + r"channels/ml/validations/[1-9][0-9]*/validate", path)):
        return True
    if method == "GET" and path == ROOT + "api-barcode/summary":
        return True
    if method == "GET" and re.fullmatch(ROOT + r"sources/intake-jobs(?:/[a-f0-9-]{36}(?:/report)?)?", path):
        return True
    if method == "GET" and re.fullmatch(ROOT + r"(?:research/automation(?:/(?:capabilities|[a-f0-9-]{36}))?|reports/periodic/(?:policy|tasks|automation))",path):
        return True
    if method == "POST" and re.fullmatch(ROOT + r"(?:research/automation(?:/[a-f0-9-]{36}/(?:step|recover|retry|cancel|proposals|select-source|revisit-references))?|reports/periodic/policy)",path):
        return True
    if method == "GET" and path == ROOT + "taxonomy/catalog":
        return True
    if method == "POST" and path in {
        ROOT + "taxonomy/catalog", ROOT + "taxonomy/review-preview",
        ROOT + "taxonomy/review-batch", ROOT + "commercial-review/preview",
        ROOT + "commercial-review/apply", ROOT + "exports/commercial/preview",
        ROOT + "exports/commercial/download",
    }:
        return True
    tail = path.removeprefix(ROOT).split("/", 1)
    if not path.startswith(ROOT) or tail[0] not in EXACT_IDS:
        return False
    suffix = tail[1] if len(tail) == 2 else ""
    if method == "GET":
        return suffix in {
            "", "evidence", "proposals", "taxonomy-review", "commercial-coverage",
            "media-review", "channels", "proposals/generation-context",
        } or bool(re.fullmatch(r"documents/local-[a-f0-9]{32}/original/[1-8]", suffix))
    return method == "POST" and (suffix in {
        "", "documents/import", "taxonomy-review", "proposals/generate", "evidence/facts/review-batch",
        "evidence/extract",
    } or bool(re.fullmatch(
        r"(?:documents/local-[a-f0-9]{32}/(?:media-rights|provenance)|"
        r"proposals/[1-9][0-9]{0,9}/review|evidence/facts/[a-f0-9]{24}/review)", suffix
    )))
