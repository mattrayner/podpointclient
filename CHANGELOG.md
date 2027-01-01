# Pod Point Client Changelog

## 2.4.0

* Add `async_set_schedules(pod, schedules)` to write an explicit list of charging schedules for a pod (including Pod Home chargers)

## 2.3.1

* Redact more from debug logs: `Authorization` and API key headers, encoded email addresses, phone numbers and vehicle registrations in URLs, more charger numbers, and the ids of charges, addresses, accounts and boosts
* A failing `on_refresh_token` callback logs only the type of the error, as its message could hold a token
* Connections are released, or closed if a reply cannot be read, on every path
* Starting and completing two-factor sign in cannot overlap with a token refresh, and keep any tighter timeouts of the session
* A client which created its own session can be used again after `async_close`
* `perpage` must be a positive number or `all`, and identifiers in URLs must be text or whole numbers
* Null or unexpected values in schedules, firmware and connectivity statuses are read as unknown, or from the other spelling of the field

## 2.3.0

* `async_get_smart_charging` returns the smart charging status along with the vehicles linked to a Pod Home charger, and their battery levels and charge limits

* One unreadable part of a charge or connectivity status no longer loses the rest of it, and a charging time which is not a whole number of seconds is `None`
* Redact vehicle and device ids from debug logs wherever they appear
* `async_delete_charge_override` accepts a `200` reply on every charger

## 2.2.2

* A client can be created outside a running event loop. Its HTTP session is created on first use, unless one is passed in
* `GET` requests no longer follow redirects, so an access token is never sent to another host
* `Charge.energy_cost` is `None`, rather than `0`, when Pod Point do not send a cost
* Prefer an active timed boost over an open-ended override when Pod Point return both
* Pods and charges whose `id` is not an integer cannot be read, instead of failing later
* Raise an error, rather than returning only part of the results, when nothing on a full page can be read and Pod Point do not say how many pages there are
* A failure to sign in because of an unexpected reply raises the new `SignInError`, an `APIError` with the status, so it is not mistaken for the reply to the request itself
* `async_set_charge_mode_smart` succeeds if there is no override to delete, as `async_delete_charge_override` does
* Schedule days sent as text are understood when setting a schedule
* Redact more from debug logs: vehicle and unit IDs, encoded URLs, cookies, proxy credentials and non-JSON error bodies. Errors no longer include the content which could not be read
* Loggers are named after their modules. `podpointclient` still controls all of them

## 2.2.1

* `async_get_charge_override` falls back to the Pod Home endpoint when the legacy one returns `403`, as setting and deleting an override already did
* `async_set_smart_charging` treats a `400` response as success when Pod Point already report the requested smart-charging state
* Reject `None` identifiers in `path_segment` and missing `user_id` values when creating a session
* Avoid chaining raw `JSONDecodeError` bodies on invalid JSON responses, and explicitly release bodyless write responses

## 2.2.0

### Breaking changes

* Require Python 3.11 or newer, dropping Python 3.9 and 3.10
* Require aiohttp 3.9 or newer
* `Auth.access_token_expiry` is timezone-aware (UTC). Compare it with `datetime.now(timezone.utc)`, not `datetime.now()`. A naive value assigned to it is treated as local time

### All changes

* Add `PodPointClient.async_sign_in`, to sign in without requesting pods. `async_credentials_verified` returning `False` means that the account has no pods
* Add a `timeout` argument to `PodPointClient`
* Add `ApiTimeoutError`, a subclass of `ApiConnectionError`, raised when Pod Point do not reply in time
* Add `ApiServerError.retry_after`, from the `Retry-After` header
* `ChargeOverrideValidationError` is now an `APIError` as well as a `ValueError`
* Refresh the access token and retry the request once when Pod Point reject it with a `401`. If the new token is rejected within five minutes too, the `401` is raised without refreshing again
* A failure to sign in during a request raises `APIError` without a status, so it is not mistaken for the response of the endpoint being called
* Unexpected sign-in statuses and Google API key errors raise `APIError` instead of `AuthError` or `SessionError`
* Keep the access token when creating a session is temporarily blocked or unavailable, instead of signing in again on every call
* Skip charges, firmware and EVSEs which cannot be read, instead of failing the whole request. It still fails if none can be read, and if any pod cannot be, so that a list of pods is never incomplete
* Use `page_count` from Pod Point when getting all pods or charges, and de-duplicate the results
* Error pages which are not valid UTF-8 raise the usual errors, instead of `UnicodeDecodeError`
* A timeout while reading a reply raises `ApiTimeoutError`
* Get, set and delete charge overrides for Pod Home chargers using the charger override endpoints directly, without trying the legacy endpoint first
* Read datetimes without an offset as UTC
* Add `Pod.last_charge_cost`, and the `idle`, `pending` and `suspended-evse` values of `StatusKeyName`
* Deleting a charge override which does not exist (`404`) counts as done
* `async_set_schedule` keeps each day's times when the pod has a schedule with times for all seven days
* `example.py` only reads from your account unless `--write` is given, and reads credentials from environment variables or prompts instead of command line arguments
* Move package metadata from `setup.py` to `pyproject.toml`, and remove the stray `__init__.py` at the root of the repository
* Test against Python 3.11 to 3.15, the lowest supported aiohttp and, weekly, the newest one
* Release only commits which are on `main`, building the package separately from the tests

## 2.1.1

* A temporarily blocked request (a `403` without a JSON body) to a Pod Home endpoint raises `ApiServerError`, instead of being treated as a charger without Pod Home support or triggering a fallback
* Unreadable responses from the Pod Home charge override and manual schedule endpoints raise `APIError` or `ApiConnectionError`, instead of `aiohttp` or JSON errors which could contain the PPID
* Add `ChargeMode.SCHEDULED`, which `Pod.charge_mode` returns for a Pod Home charger with smart charging off and no override. This was `MANUAL`, which now only means that charging is always on. An unknown smart charging status gives `None`
* `async_set_charge_mode_smart` enables smart charging after removing overrides when falling back to the Pod Home endpoints
* Choose the override which still applies, then the most recent, whatever order Pod Point return them in
* Accept empty (`204`) responses when reading schedules or creating an override
* Do not send Pod Home or connectivity requests for a pod without a PPID
* Encode identifiers used in URLs, and do not follow redirects when sending data
* Redact PPIDs in smart charging URLs, `address_id`, and lower case bearer tokens and PPIDs, and never log broken JSON which follows a byte order mark or `)]}'`

## 2.1.0

* Add support for Pod Home charger-centric APIs:
  * `async_get_smart_charging_status` and `async_set_smart_charging` (`GET`/`PATCH /smart-charging/delegated-controls/{ppid}`)
  * `async_get_charger_charge_overrides`, `async_set_basic_charge_mode_always_on`, and `async_set_basic_charge_mode_scheduled` (`GET`/`POST`/`DELETE /chargers/{ppid}/charge-overrides`)
  * `async_get_manual_schedules` (`GET /chargers/{ppid}/manual-schedules`)
* Fall back automatically to Pod Home endpoints when legacy `/api3/v5/units/{unit_id}/charge-override` returns `403`
* Add `Pod.smart_charging_status`, `Pod.manual_schedules`, and `Pod.is_pod_home`, and derive `Pod.charge_mode` from `smart_charging_status` when present
* Add `APIWrapper.patch` support

## 2.0.2

* A `403` without a JSON body, as returned when requests are temporarily blocked, raises `ApiServerError` instead of `AuthError` or `SessionError`, so it is not mistaken for rejected credentials

## 2.0.1

* Fix firmware serial number, version and update status always being empty, as Pod Point send them in camelCase

## 2.0.0

**2FA restriction:** Pod Point have made an active decision to prevent third parties from requesting SMS verification codes, so accounts with 2FA enabled cannot currently sign in with this library. The two-step verification methods remain, but should not be expected to succeed.

### Breaking changes

* Rate limiting (429), server errors (5xx) and throttled sign-ins raise `ApiServerError`, a connection error, instead of `AuthError`, `SessionError` or `APIError`
* Malformed token or session responses raise `APIError` instead of `AuthError` or `SessionError`
* Non-JSON responses raise `APIError` instead of `aiohttp.ContentTypeError`, so catching `aiohttp.ClientError` no longer catches them
* `async_update_access_token` raises, instead of returning `False`, when there is no session data
* `Auth.user_id` and `Session.user_id` are strings, not ints
* The `StrEnum` and `async-timeout` dependencies are removed
* Location and connectivity objects compare by identity, not value
* `Pod.charge_mode` is `SMART`, not `None`, once an override has expired

### All changes

* URL-encode the refresh token when exchanging it
* Stop logging "Something really wrong happened" for ordinary API errors
* Publish releases to PyPI using trusted publishing instead of an API token
* Ship a `py.typed` marker and fix the type annotations, which are now checked with mypy in strict mode. Values read from the API are typed `Optional`, as Pod Point can return `null` or leave them out, so type checkers will ask you to handle `None`. Methods that can return nothing, such as `async_get_pod`, `async_get_user` and `async_get_charge_override`, are typed to say so. `ChargeOverride.ppid` and `ConnectivityStatus.ppid` are typed as strings, and `Pod.Status` names as plain strings, matching what the API returns
* `Auth.user_id` and `Session.user_id` are now always strings, typed `Optional[str]`. Pod Point sends an int, which is now converted with `str()` when the session is created. This was a judgement call: the id is only used in URLs, so requests are unchanged
* `on_refresh_token` is no longer called with `None` if a token response has no refresh token
* Redact personal data and secrets from logs and error messages. Non-JSON error bodies are no longer included
* Rate limiting (429), server errors (5xx) and sign-ins throttled by Google (such as `TOO_MANY_ATTEMPTS_TRY_LATER`) now raise the new `ApiServerError` instead of `AuthError`, `SessionError` or `MfaError`, so they are not mistaken for rejected credentials. It subclasses `ApiConnectionError`. `async_start_mfa` still raises `MfaError` for these, with the status
* A 429 or 5xx from any other call, such as getting pods or charges, now raises `ApiServerError`, a connection error, instead of a plain `APIError`
* A malformed token or session response with a success status now raises `APIError` instead of `AuthError` or `SessionError`
* Every `APIError` has a `status`, set to the HTTP status when the error came from a response
* Add `PodPointClient.async_close` and `async with` support, closing only a session the client created
* A session response with no session data now raises `APIError` instead of returning `False`
* Add `SessionError.status`
* Parse timestamps with `+0100` style offsets or unusual fractions on Python 3.9 and 3.10
* Fix an error while creating the session leaving the client making requests without a user id until the token expired
* Non-JSON or unreadable responses now raise `APIError` / `ApiConnectionError`
* Fix `async_get_all_pods` and `async_get_all_charges` crashing when `perpage` is a string
* `Pod.charge_mode` reports `SMART`, not `None`, once an override has expired
* Fix `Vehicle.endYear` returning the start year
* Fix crashes when the API returns `null` for nested objects or lists, or a vehicle has no image
* Fix unrelated location and connectivity objects comparing as equal. These now compare by identity
* Fix `example.py` on Python 3.14
* Remove the `async-timeout` dependency, using `aiohttp.ClientTimeout` instead. Tighter timeouts set on your own session still apply
* Require aiohttp 3.8 or newer
* Drop the `StrEnum` dependency. Enum values and string output are unchanged
* Run the tests against aiohttp 3.14, the version Home Assistant ships, instead of holding them below it

## v1.7.0

* Add SMS two-step verification support - @davidcollom
  * Add `MfaRequired`, `MfaError` and `MfaInvalidCode` errors
  * Add `Auth.async_start_mfa` and `Auth.async_complete_mfa`
  * Add `refresh_token` and `on_refresh_token` arguments to `PodPointClient`
* A refresh token rejected by Google now falls back to password sign-in
* Require Python 3.9 or newer
* Fix `RuntimeError: no running event loop` when importing the client outside an event loop - @jamesonuk
* `Client.async_set_schedule` now keeps the pod's existing schedule times (taken from its first schedule, including overnight windows) - @blundell
* Fix `Client.async_set_charge_mode_smart` not updating the access token first
* Fix crashes in `ChargeOverride.to_json`, `Pod.charge_mode`, serialising a connector with no socket, and `ConnectivityStatus` with no EVSEs or connectors
* Fix a crash when a charge schedule has a null status
* Declare the `async-timeout` dependency, and remove the unrelated `pyt` dependency

## v1.6.1

* Add `Pod.connectivity_status` - @mattrayner

## v1.6.0

* Add getting connection status from API:
  * `Client.async_get_connection_status` - @mattrayner
* Add support for charge override deletion:
  * Add `Client.async_delete_charge_override` - @mattrayner
* Add `ConnectivityStatus` - @mattrayner
* Add `Pod.offering_energy` - @mattrayner
* Add `Pod.last_message_at` - @mattrayner
* Add `Pod.charging_state` - @mattrayner
* Add `SUSPENDED_EV` to Pod state Enums - @mattrayner

## v1.5.0

* Add support for refreshing expired tokens, rather than grabbing new ones each time
* Update example.py to demonstrate token expiry

## v1.4.3

* Remove additional / from pod point api calls

## v1.4.2

* Fix an issue with `Session` inside of `Auth` causing token re-authentication to fail

## v1.4.1

* Add additional debug logs for testing new google auth

## v1.4.0

* Update auth system to new Google-based auth from Pod Point

## v1.3.1

* Add `pytz` as a dependency
* Fix `Pod.charge_mode` bug

## v1.3.0

* Migrate to API v5 - @mattrayner
* Add support for charge overrides:
  * Add `ChargeMode` enum - @mattrayner
  * Add `ChargeOverride` - @mattrayner
  * Add `Client.async_get_charge_override` - @mattrayner
  * Add `Client.async_set_charge_override` - @mattrayner
  * Add `Client.async_set_charge_mode_manual` - @mattrayner
  * Add `Client.async_set_charge_mode_smart` - @mattrayner
  * Add `Pod.charge_override` - @mattrayner
  * Add `Pod.charge_mode` - @mattrayner
* Add api wrapper delete support

## v1.2.0

* Add `User` - @mattrayner
* Add `Client.async_get_user_info` - @mattrayner

## v1.1.0

* Add `Firmware` to `Pod` - @mattrayner
* Add `Client.async_get_firmware` call - @mattrayner

## v1.0.0

* Add lightweight credential verification call - @mattrayner
* Add support for pagination rather than just adding 'perpage=all' - @mattrayner
* Updated README with new instructions - @mattrayner
* Fixed GitHub Actions - @mattrayner
  * Added code coverage artifacts, so you can download the cov report for a run
* Refactored code to improve dryness - @mattrayner
* Added additional testing dependencies - @mattrayner
* Add CD pipeline, when a new tag/release is pushed, auto-publish to PyPi - @mattrayner

## v0.3.0

* Add http_debug flag - @mattrayner
* When enabled, complete response bodies will be sent to logger.debug
* Restructured helpers and other classes so that they made more sense - @mattrayner
* Completed a pylon pass to standardize the code base - @mattrayner
* Improved test coverage - @mattrayner

## v0.2.2

* Make timestamp=XXX optional, and off by default
* Greatly improve test coverage

## v0.2.1

* Add charge duration seconds to Charge allowing for more granular tracking of charging time

## v0.2.0

* Add `ChargeDuration` to `Charge` as `charge.charge_duration`
  * Charge duration is the amount of time during a charge 'session' spent delivering power. Available as `raw` int duration and as `formatted` value e.g. '1 hour 32 minutes', '<5 minutes', '2 hours 5 minutes' etc.
  * String-ing a ChargeDuration returns the formatted string and Int-ing a ChargeDuration returns the raw value

## v0.1.3

* Stop supressing `AuthError` and `SessionError`. This allows upstream clients to correctly handle these.

## v0.1.2

* Add placeholder values for pods:
  * `.total_kwh`
  * `.current_kwh`
  * `.charges`

## v0.1.1

* Add `.home` attribute to `Pod` objects

## v0.1.0

* Add 'Charges' functionality
* Update README

## v0.0.9

* Fix issues with imports and testing

## v0.0.1

* Initial client with basic functionality for Home Assistant component
  * Get all user pods
  * Update schedules

* Created initial mapping classes:
  * Pod
  * Schedule
  * Charge

* Added initial base test coverage

* Setup initial README

* Added MIT License

* Created CHANGELOG
