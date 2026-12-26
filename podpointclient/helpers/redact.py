"""Remove personal data and secrets from anything which is logged or raised"""
import json
import re
from typing import Any

REDACTED = "**REDACTED**"

# Compared with keys lower cased and without punctuation. Keys ending in 'token',
# 'secret', 'password' or 'cookie' are also sensitive
SENSITIVE_KEYS = {
    "email", "emailaddress", "name", "firstname", "lastname", "fullname", "displayname",
    "surname", "forename", "givenname", "familyname", "dob", "dateofbirth",
    "phone", "phonenumber", "phoneinfo", "mobile", "mobilenumber",
    "billingaddress", "address", "addressid", "address1", "address2", "address3",
    "addressline1", "addressline2", "addressline3", "line1", "line2", "line3",
    "street", "town", "city", "county", "postcode", "postalcode", "zip", "zipcode",
    "businessname", "location", "lat", "lng", "latitude", "longitude", "description",
    "authorization", "apikey", "key", "sessionid", "sessioninfo",
    "mfapendingcredential", "mfaenrollmentid",
    "userid", "unitid", "uid", "uuid", "localid", "ppid", "serialnumber",
    "registration", "registrationnumber", "vehicleregistration", "vin",
    "enodeuserid", "enodevehicleid", "vehicleregistrationplate",
    "thirdpartymanagerproviderid", "vehicleid", "vehiclelinkid", "deviceid",
    "interventions", "vehicleinformation", "registrationplate", "licenseplate", "licenceplate", "numberplate",
}

SENSITIVE_SUFFIXES = ("token", "secret", "password", "cookie")

# Objects whose own 'id' identifies the user, their session or their unit. The pod of a
# charge has the id of its unit
SENSITIVE_ID_PARENTS = {
    "users", "sessions", "unit", "pod", "vehicle", "vehicles",
    "vehiclelinks", "intents", "overrides", "chargeoverrides",
    "billingevent", "organisation", "delegatedcontrols",
}

# Wrapper keys which pass their parent context down to children
TRANSPARENT_PARENTS = {"data"}

# Objects whose name and description are catalogue or error text, not personal data
PUBLIC_NAME_PARENTS = {"model", "status", "statuses", "make", "socket", "error", "errors"}

# These must stay linear, as bodies can be large: each may only start matching at
# the beginning of a run of characters, or must consume the whole run
TEXT_PATTERNS = [
    # Userinfo in URLs, including single-label hosts like squid:3128
    (re.compile(r"(https?://)[^/?#\s]+@", re.IGNORECASE), rf"\1{REDACTED}@"),
    # The same in an encoded URL
    (
        re.compile(
            r"(https?%3A%2F%2F)(?:[^/?#\s%]|%(?!2F|3F|23|40))+%40", re.IGNORECASE
        ),
        rf"\1{REDACTED}%40",
    ),
    # Query strings (including %3F-encoded) can hold keys and tokens
    (
        re.compile(
            r"(https?://(?:[^?\s'\")%]|%(?!3[fF]))+)(?:(?:\?|%3[fF])[^\s'\")]*)?",
            re.IGNORECASE,
        ),
        r"\1",
    ),
    # Form encoded values
    (
        re.compile(
            r"((?:refresh_token|refreshToken|access_token|accessToken|id_token|idToken"
            r"|password|key|mfaPendingCredential|mfaEnrollmentId"
            r"|sessionInfo|sessionId|session_id|token|phone|mobile|oobCode|registration"
            r"|(?:\b|(?<=%3F)|(?<=%26))(?:code|vin|vrm|sig|signature|\w*secret))=)[^&\s'\")]+",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED}",
    ),
    # The same in an encoded URL, where %26 separates the values
    (
        re.compile(
            r"((?:refresh_?token|access_?token|id_?token|password|key"
            r"|mfaPendingCredential|mfaEnrollmentId|sessionInfo|session_?id"
            r"|token|phone|mobile|oobCode|registration"
            r"|(?:\b|(?<=%3F)|(?<=%26))(?:code|vin|vrm|sig|signature|\w*secret))%3D)"
            r"(?:[^&\s'\")%]|%(?!26))+",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED}",
    ),
    # Cookie headers
    (re.compile(r"((?:Set-)?Cookie:[ \t]*)[^\r\n]+", re.IGNORECASE), rf"\1{REDACTED}"),
    (re.compile(r"Bearer(?:\s|%20|\+)+[\w.~+/=%-]+", re.IGNORECASE), f"Bearer {REDACTED}"),
    # Authorization and API key headers (after Bearer so standalone Bearer tokens stay recognisable)
    (
        re.compile(r"((?:Authorization|x-(?:goog-)?api-key):[ \t]*)[^\r\n]+", re.IGNORECASE),
        rf"\1{REDACTED}",
    ),
    # User, unit, and charger ids/PPIDs in URL paths (including %2F-encoded slashes)
    (
        re.compile(
            r"((?:/|%2F)(?:users|units|chargers|vehicles|delegated-controls"
            r"|charges|sessions|pods|addresses|accounts|charge-overrides"
            r"|manual-schedules|vehicle-links)(?:/|%2F))"
            r"(?:[^/\s?'\")%]|%(?!2[fF]|3[fF]))+",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(
            r"(?<![\w.+%-])[\w.+%-]+(?:@|%40|%2540)[\w-]{1,63}(?:(?:\.|%2E|%252E)[\w-]{1,63}){1,8}",
            re.IGNORECASE,
        ),
        REDACTED
    ),
    (re.compile(r"PS[A-Z]-\d+(?:-[A-Z0-9]+)*", re.IGNORECASE), REDACTED),
    # Each identifies an account, a vehicle, or something which belongs to them
    (re.compile(
        r"(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f])", re.IGNORECASE
    ), REDACTED),
]

# Runs which may hold JSON web tokens, which can follow other characters, such
# as 'id_' or '%3D'. Taking each run whole keeps this linear
DOTTED_RUN = re.compile(r"(?:[\w.=-]|%2[DE]|%5F|%3D)+", re.IGNORECASE)
JWT_SPLIT = re.compile(r"(\.|%2E)", re.IGNORECASE)

def _redact_jwts(match: "re.Match[str]") -> str:
    tokens = JWT_SPLIT.split(match[0])
    parts = tokens[0::2]
    seps = tokens[1::2]
    result: list[str] = []
    index = 0
    while index < len(parts):
        start = parts[index].find("eyJ")
        if start >= 0 and index + 2 < len(parts) and parts[index + 1]:
            result.append(parts[index][:start] + REDACTED)
            sep_index = index + 2
            index += 3
        else:
            result.append(parts[index])
            sep_index = index
            index += 1
        if sep_index < len(seps):
            result.append(seps[sep_index])
    return "".join(result)

def redact(data: Any, parent: str | None = None) -> Any:
    """Return a redacted copy of decoded JSON, leaving the original untouched.

    This never raises, as it is used while logging."""
    try:
        return _redact(data, parent)
    except Exception:  # pylint: disable=broad-except
        return REDACTED

def _redact(data: Any, parent: str | None) -> Any:
    if isinstance(data, dict):
        result: dict[Any, Any] = {}
        for key, value in data.items():
            normalised = re.sub(r"[^a-z0-9]", "", str(key).lower())
            sensitive = (
                normalised in SENSITIVE_KEYS
                or normalised.endswith(SENSITIVE_SUFFIXES)
                or (normalised == "id" and parent in SENSITIVE_ID_PARENTS)
            )
            if (
                normalised in ("name", "description")
                and parent in PUBLIC_NAME_PARENTS
                and isinstance(value, str)
            ):
                sensitive = False

            safe_key = redact_text(key) if isinstance(key, str) else key
            if sensitive and value not in (None, ""):
                result[safe_key] = REDACTED
            else:
                next_parent = (
                    parent
                    if normalised in TRANSPARENT_PARENTS and parent in SENSITIVE_ID_PARENTS
                    else normalised
                )
                result[safe_key] = _redact(value, next_parent)
        return result

    if isinstance(data, list):
        return [_redact(item, parent) for item in data]

    if isinstance(data, str):
        return redact_text(data)

    return data

def redact_text(text: Any) -> str:
    """Redact recognisable secrets and identifiers from free text, such as a URL"""
    try:
        text = str(text)
        for pattern, replacement in TEXT_PATTERNS:
            text = pattern.sub(replacement, text)
        return DOTTED_RUN.sub(_redact_jwts, text)
    except Exception:  # pylint: disable=broad-except
        return REDACTED

def redact_body(body: str) -> str:
    """Redact a response body. Anything other than a JSON object or list is
    omitted, as there is no reliable way to find personal data echoed within it."""
    if not body:
        return ""

    try:
        data = json.loads(body)
        if isinstance(data, (dict, list)):
            return json.dumps(redact(data))
    except Exception:  # pylint: disable=broad-except
        pass

    return f"<non-JSON body omitted, {len(body)} characters>"

def debug_error_body(body: str, content_type: str | None = None) -> str:
    """An error body for debug logs, omitting non-JSON bodies."""
    redacted = redact_body(body)
    if not redacted.startswith("<non-JSON"):
        return redacted

    safe_content_type = re.sub(r"[\r\n]+", " ", redact_text(content_type)).strip()
    return f"Non-JSON error body ({safe_content_type}): {redacted}"
