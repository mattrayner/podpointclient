# Pod Point Client

> [!IMPORTANT]
> **Two-factor authentication (2FA) is not supported by Pod Point for third parties.** Pod Point have made an active decision to prevent third parties from requesting SMS verification codes, so accounts with 2FA enabled cannot currently sign in with this library. Disable 2FA in the 'original' Pod Point app to use it.

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

![Project Maintenance][maintenance-shield]
[![BuyMeCoffee][buymecoffeebadge]][buymecoffee]

_Unofficial API client for [Pod Point][pod_point_web] with a focus on home users._


## Installation

```bash
pip install podpointclient
```

Requires Python 3.11 or newer and aiohttp 3.9 or newer.

## Usage

The [Pod Point Client][pod_point_client] supports the following methods:

Method | Description
---|---
`async_sign_in()` | *Sign in without requesting any pods* - Raises an error if signing in fails.
`async_credentials_verified()` | *Sign in and check that the account has at least one pod* - Returns `bool`. `False` means that signing in worked but the account has no pods; rejected credentials raise `AuthError` or `SessionError`.
`async_get_all_pods(perpage=5, includes=None)` | *Get all pods from a user's account* - Returns a list of `Pod` objects. Optional `includes` can be used to change what will be returned. Defaults to all data.
`async_get_pods(perpage=5, page=1, includes=None)` | *Get pods from a user's account* - Returns a list of `Pod` objects. `perpage` can be 'all', or a number. Can get additional pages with `page` attribute. `includes` is a list of additional information pulled for the Pod. Pass an empty list to `includes` for minimal information or `None` for full data (defaults to `None`).
`async_get_pod(pod_id=1234)` | *Gets an individual pod* - Returns a single `Pod`, or `None` if there is no match. *_NOTE: The Pod Point API does not support a single-pod return so this method gets all pods and filters._*
`async_set_schedule(enabled=_bool_, pod=_Pod_)` | *Updates a pod with a week of schedules that will enable or disable charging* - See setting charging schedules for more information on how this works.
`async_get_all_charges(perpage=50)` | *Get all charges from a user's account* - Returns a list of `Charge` objects.
`async_get_charges(perpage=5, page=1)` | *Get charges for a user* - Returns a list of `Charge` objects. `perpage` can be 'all', or a number. Can get additional pages with `page` attribute.
`async_get_firmware(pod=_Pod_)` | *Get firmware information for a pod* - Returns a list of `Firmware` objects.
`async_get_user(includes=None)` | *Get current user account information* - Returns a `User` object including account balance, units and vehicles. `includes` is a list of additional information pulled for a User. Pass an empty list to `includes` for minimal information or `None` for full data (defaults to `None`)
`async_get_charge_override(pod=_Pod_)` | *Get the current charge override for a pod* - Returns a `ChargeOverride` object, or `None` if there is no override.
`async_set_charge_override(pod=_Pod_, hours=0, minutes=0, seconds=0)` | *Set a charge override for a pod* - Returns a `ChargeOverride` object.
`async_delete_charge_override(pod=_Pod_)` | *Delete a charge override for a pod* - Returns a boolean.
`async_set_charge_mode_manual(pod=_Pod_)` | *Set a pod to manual charge mode* - Returns a boolean.
`async_set_charge_mode_smart(pod=_Pod_)` | *Set a pod to smart charge mode* - Returns a boolean.
`Pod.charge_mode` (property) | *The current charge mode for a pod* - A `ChargeMode`, or `None` if it cannot be determined. `SCHEDULED` is only used for Pod Home chargers.
`async_get_smart_charging_status(pod=_Pod_)` | *Get whether Pod Home smart charging is on* - Returns `'ACTIVE'`, `'INACTIVE'`, or `None` if the charger does not support it.
`async_get_smart_charging(pod=_Pod_)` | *Get the smart charging status and the vehicles linked to the charger* - One request, as is just getting the status. Returns a `SmartCharging`, whose `primary_vehicle` has the `battery_level` and `charge_limit` last reported by its manufacturer, at `last_updated`. `None` if the charger does not support smart charging. This is personal data.
`async_set_smart_charging(pod=_Pod_, enabled=_bool_)` | *Turn Pod Home smart charging on or off* - Returns a boolean.
`async_get_charger_charge_overrides(pod=_Pod_)` | *Get the current override for a Pod Home charger* - Returns a `ChargeOverride` object, or `None` if there is no override.
`async_get_manual_schedules(pod=_Pod_)` | *Get the schedules of a Pod Home charger* - Returns a list of `Schedule` objects.
`async_set_basic_charge_mode_always_on(pod=_Pod_)` | *Let a Pod Home charger charge at any time* - Returns a boolean.
`async_set_basic_charge_mode_scheduled(pod=_Pod_)` | *Return a Pod Home charger to its schedule* - Returns a boolean.
`async_get_connectivity_status(pod=_Pod_)` | *Get the current connectivity status for a pod* - Returns a `ConnectivityStatus` object.

### Example

Included in the project is `example.py` which walks through a common scenario:

1. Get all pods
1. Get firmware and serial number data for one pod
1. Get information from the last charge, the charge override and the connectivity status
1. Refresh the access token

It only reads from your account. With `--write` it also changes your first charger: it disables the charging schedule, then sets and deletes a charge override.

The email address and password are read from the `PODPOINT_EMAIL` and `PODPOINT_PASSWORD` environment variables, or you are prompted for them:

```bash
python3 example.py
```

### Pagination

`async_get_all_pods` and `async_get_all_charges` request every page, and de-duplicate the results.

### Timeouts

Pass `timeout`, in seconds, to `PodPointClient` to change how long it waits for each request. The default is 10.

### Closing the client

If you don't pass a `session`, close the client when you are done, either with `await client.async_close()` or by using `async with PodPointClient(...) as client:`.

### Two-step verification

If an account uses SMS two-step verification, sign-in raises `MfaRequired`. Pod Point currently block the SMS request, so catch it to tell your user rather than expecting the flow below to succeed:

```python
try:
    await client.async_credentials_verified()
except MfaRequired:
    await client.auth.async_start_mfa()
    await client.auth.async_complete_mfa(input("SMS code: "))
```

Pass `on_refresh_token` to `PodPointClient` to be told about new refresh tokens, and pass the saved value back as `refresh_token` to sign in again without another SMS.

### Errors

Every error is an `APIError`, and errors raised from an HTTP response expose its status as `.status`.

If Pod Point reject the access token with a `401`, the client refreshes it and retries the request once before raising.

Error | Meaning
---|---
`AuthError`, `SessionError` | *The email, password or refresh token was rejected* - Ask the user to sign in again.
`MfaRequired` | *The password was accepted and an SMS code is needed* - See two-step verification. A subclass of `AuthError`.
`MfaInvalidCode` | *The SMS code was wrong* - Ask for the code again. A subclass of `MfaError`.
`MfaError` | *The SMS challenge could not be started or completed, including when the verification service could not be reached. `async_start_mfa` also raises it, with the response's `status`, for rate limiting or server errors* - A subclass of `AuthError`.
`ApiConnectionError` | *Pod Point could not be reached* - Retry later.
`ApiTimeoutError` | *Pod Point did not reply in time. A write may still have been made* - A subclass of `ApiConnectionError`.
`ApiServerError` | *Rate limiting (429), a server error (5xx), a `403` which is not a JSON object (requests being blocked) or a sign-in throttled by Google, from any call except `async_start_mfa`* - A subclass of `ApiConnectionError`, never of `AuthError`. `.retry_after` is the number of seconds to wait, from the `Retry-After` header, or `None`. Retry later.
`ChargeOverrideValidationError` | *The duration given to `async_set_charge_override` is not valid* - Also a `ValueError`.
`SignInError` | *Pod Point gave an unexpected reply while signing in* - The request which needed the sign-in was not sent, though an earlier one of the same call may have been, and the credentials may be fine.
`APIError` | *Anything else, such as an unexpected response or a pod which cannot be read* - The base class of all of these.

### Setting charging schedules

> **NOTE:** According to Pod Point, schedules can take up to 5 minutes to be recognised by a device. This applies to both updating of a schedule affecting a device, and the device recognising that it is active/inactive due to entering/exiting a schedule window.

`async_set_schedule` turns the schedule on or off for all days of the week. If the pod has one schedule for each of the seven days with times, each day's times are kept. Otherwise the start and end times of its first schedule are applied to every day. Without existing schedule times, by default it is designed to be used as an on/off switch for charging and creates a schedule lasting 1 second, from 00:00:00 - 00:00:01.

Due to the delay in pods recognising that they are in/out of a schedule this realistically means charging is turned off when this schedule is enabled.

`async_set_schedule` does not accept a start or end time; set those in the Pod Point app.


## Contributions are welcome!

If you want to contribute to this please read the [Contribution guidelines](CONTRIBUTING.md).

[pod_point_web]: https://pod-point.com
[pod_point_client]: https://github.com/mattrayner/podpointclient
[buymecoffee]: https://www.buymeacoffee.com/mattrayner
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?style=for-the-badge
[commits-shield]: https://img.shields.io/github/commit-activity/y/mattrayner/podpointclient.svg?style=for-the-badge
[commits]: https://github.com/mattrayner/podpointclient/commits/master
[license-shield]: https://img.shields.io/github/license/mattrayner/podpointclient.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-Matt%20Rayner-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/mattrayner/podpointclient.svg?style=for-the-badge
[releases]: https://github.com/mattrayner/podpointclient/releases
