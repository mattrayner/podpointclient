"""Endpoints from PodPoint"""

AUTH = '/auth'
SESSIONS = '/sessions'
USERS = '/users'
PODS = '/pods'
UNITS = '/units'
CHARGE_SCHEDULES = '/charge-schedules'
MANUAL_SCHEDULES = '/manual-schedules'
CHARGES = '/charges'
CHARGE_OVERRIDE = '/charge-override'
CHARGE_OVERRIDES = '/charge-overrides'
CHARGERS = '/chargers'
CONNECTIVITY_STATUS = '/connectivity-status'
DELEGATED_CONTROLS = '/smart-charging/delegated-controls'
FIRMWARE = '/firmware'

MOBILE_API_BASE = 'mobile-api.pod-point.com'
API_BASE = f"{MOBILE_API_BASE}/api3/"
API_VERSION = 'v5'
API_BASE_URL = f"https://{API_BASE}{API_VERSION}"

MOBILE_API_BASE_URL = f"https://{MOBILE_API_BASE}"

"""Google endpoint, used for auth"""
GOOGLE_KEY = '?key=AIzaSyCwhF8IOl_7qHXML0pOd5HmziYP46IZAGU'
PASSWORD_VERIFY = f"/verifyPassword{GOOGLE_KEY}"
TOKEN = f"/token{GOOGLE_KEY}"

GOOGLE_BASE = 'www.googleapis.com/identitytoolkit/v3/relyingparty'
GOOGLE_BASE_URL = f"https://{GOOGLE_BASE}"

GOOGLE_TOKEN_BASE = 'securetoken.googleapis.com/v1'
GOOGLE_TOKEN_BASE_URL = f"https://{GOOGLE_TOKEN_BASE}"

GOOGLE_MFA_BASE_URL = "https://identitytoolkit.googleapis.com/v2/accounts/mfaSignIn"
MFA_START = f"{GOOGLE_MFA_BASE_URL}:start{GOOGLE_KEY}"
MFA_FINALIZE = f"{GOOGLE_MFA_BASE_URL}:finalize{GOOGLE_KEY}"
