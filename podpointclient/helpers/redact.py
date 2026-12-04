"""Remove personal data and secrets from anything which is logged or raised"""
import json
import re
from typing import Any

REDACTED = "**REDACTED**"

# Compared with keys lower cased and without underscores or hyphens
SENSITIVE_KEYS = {
    "email", "name", "firstname", "lastname", "fullname", "displayname",
    "phone", "phonenumber", "phoneinfo", "mobile",
    "billingaddress", "address", "address1", "address2", "town", "postcode", "businessname",
    "location", "lat", "lng", "latitude", "longitude", "description",
    "password", "authorization", "sessionid", "sessioninfo",
    "mfapendingcredential", "mfaenrollmentid",
    "userid", "uid", "uuid", "localid", "ppid", "serialnumber",
}

# Objects whose own 'id' identifies the user or their session
SENSITIVE_ID_PARENTS = {"users", "sessions"}

TEXT_PATTERNS = [
    # Query strings can hold keys and tokens
    (re.compile(r"(https?://[^\s?'\"]+)\?[^\s'\")]*"), r"\1"),
    # User ids and PPIDs in URL paths
    (re.compile(r"(/(?:users|chargers)/)[^/\s?'\"]+"), rf"\1{REDACTED}"),
    (re.compile(r"[\w.+-]+(?:@|%40)[\w-]+(?:\.[\w-]+)+"), REDACTED),
    (re.compile(r"Bearer\s+[\w.~+/=-]+"), f"Bearer {REDACTED}"),
    # JSON web tokens
    (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*"), REDACTED),
    (re.compile(r"PSL-\d+"), REDACTED),
]

def redact(data: Any, parent: str = None) -> Any:
    """Return a redacted copy of decoded JSON, leaving the original untouched"""
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            normalised = re.sub(r"[_-]", "", str(key).lower())
            sensitive = (
                normalised in SENSITIVE_KEYS
                or normalised.endswith("token")
                or (normalised == "id" and parent in SENSITIVE_ID_PARENTS)
            )
            if sensitive and value not in (None, ""):
                result[key] = REDACTED
            else:
                result[key] = redact(value, normalised)
        return result

    if isinstance(data, list):
        return [redact(item, parent) for item in data]

    if isinstance(data, str):
        return redact_text(data)

    return data

def redact_text(text: Any) -> str:
    """Redact recognisable secrets and identifiers from free text, such as a URL"""
    text = str(text)
    for pattern, replacement in TEXT_PATTERNS:
        text = pattern.sub(replacement, text)
    return text

def redact_body(body: str) -> str:
    """Redact a response body. Anything other than a JSON object or list is
    omitted, as there is no reliable way to find personal data echoed within it."""
    if not body:
        return ""

    try:
        data = json.loads(body)
        if isinstance(data, (dict, list)):
            return json.dumps(redact(data))
    except (ValueError, RecursionError):
        pass

    return f"<non-JSON body omitted, {len(body)} characters>"
