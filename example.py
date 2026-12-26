"""See what podpointclient can do with your own charger.

    python3 example.py                      Show your account, charger and last charges
    python3 example.py --boost 30           Charge now, for 30 minutes
    python3 example.py --help               List everything it can do

Without an option it only reads: nothing about your charger is changed.
"""
import argparse
import asyncio
import getpass
import logging
import os
import sys

from podpointclient.client import PodPointClient
from podpointclient.errors import (
    ApiConnectionError,
    APIError,
    ApiServerError,
    AuthError,
    MfaRequired,
    SessionError,
)

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def known(value, unit=""):
    """Pod Point leave many values out, which the client gives as None"""
    return "unknown" if value is None else f"{value}{unit}"


async def load_pod_home(client, pod):
    """Find out if Pod Home manages this charger, and fill in what only it has.

    Do this before reading pod.charge_mode or changing the mode: both depend on it."""
    smart_charging = await client.async_get_smart_charging(pod)
    if smart_charging is None:
        return
    pod.smart_charging_status = smart_charging.status
    pod.vehicle = smart_charging.primary_vehicle
    pod.manual_schedules = await client.async_get_manual_schedules(pod)
    pod.charge_override = await client.async_get_charger_charge_overrides(pod)


async def show_account(client):
    """The account holder's balance"""
    print("\nAccount")
    user = await client.async_get_user()
    if user is not None and user.account is not None:
        # In the smallest unit of the currency, such as pence
        print(f"  Balance: {known(user.account.balance)} ({known(user.account.currency)}, in pence or cents)")


async def show_charger(client, pod):
    """Everything about one charger"""
    print(f"\nCharger {pod.ppid}")
    print(f"  Model: {known(pod.model.name)}")
    print(f"  Status: {', '.join(known(status.name) for status in pod.statuses) or 'unknown'}")
    print(f"  Managed by Pod Home: {'yes' if pod.is_pod_home else 'no'}")
    print(f"  Charge mode: {known(pod.charge_mode)}")

    override = pod.charge_override
    if override is not None and override.active:
        print(f"  Boost: until {override.ends_at}")
    else:
        print("  Boost: none")

    connectivity = await client.async_get_connectivity_status(pod)
    if connectivity is not None:
        print(f"  Connection: {known(connectivity.connectivity_status)}")
        print(f"  Car: {known(connectivity.charging_state)}")
        print(f"  Offering power: {known(connectivity.offering_energy)}")
        print(f"  Last heard from: {known(connectivity.last_message_at)}")

    for firmware in await client.async_get_firmware(pod):
        print(f"  Firmware update available: {known(firmware.update_available)}")

    if pod.vehicle is not None:
        # Sent by the car's manufacturer, so it can be hours old
        print(f"  Car battery: {known(pod.vehicle.battery_level, '%')}, as of {known(pod.vehicle.last_updated)}")
        print(f"  Car charge limit: {known(pod.vehicle.charge_limit, '%')}")

    print("  Schedule, when charging is allowed:")
    schedules = pod.manual_schedules if pod.is_pod_home else pod.charge_schedules
    for schedule in schedules:
        day = DAYS[schedule.start_day - 1] if schedule.start_day in range(1, 8) else "Unknown day"
        state = "on" if schedule.is_active else "off"
        print(f"    {day}: {schedule.start_time} to {schedule.end_time} ({state})")


async def show_charges(client):
    """The newest few charges"""
    print("\nLast charges")
    for charge in await client.async_get_charges(perpage=3, page=1):
        ended = charge.ends_at or "still plugged in"
        print(f"  {known(charge.starts_at)} to {ended}")
        print(f"    Energy: {known(charge.kwh_used, ' kWh')}")
        print(f"    Time spent charging: {known(charge.charging_duration.raw, ' seconds')}")
        print(f"    Cost: {known(charge.energy_cost, ' (in pence or cents)')}")


async def change_charger(client, pod, args):
    """Make the change which was asked for. Returns whether there was one, and if it worked"""
    if args.boost is not None:
        print(f"Starting a boost of {args.boost} minutes")
        return True, await client.async_set_charge_override(
            pod, hours=args.boost // 60, minutes=args.boost % 60
        ) is not None
    if args.stop_boost:
        print("Stopping the boost")
        return True, await client.async_delete_charge_override(pod)
    if args.smart_charging is not None:
        enabled = args.smart_charging == "on"
        print(f"Turning smart charging {args.smart_charging}")
        # This works for every charger, once load_pod_home() has been called
        if enabled:
            return True, await client.async_set_charge_mode_smart(pod)
        return True, await client.async_set_charge_mode_manual(pod)
    if args.basic_mode is not None:
        if not pod.is_pod_home:
            print("Only chargers managed by Pod Home have a basic charging mode")
            return True, False
        if pod.smart_charging_status == "ACTIVE":
            print("Turn smart charging off first: --smart-charging off")
            return True, False
        print(f"Setting the basic charging mode to {args.basic_mode}")
        if args.basic_mode == "always-on":
            return True, await client.async_set_basic_charge_mode_always_on(pod)
        return True, await client.async_set_basic_charge_mode_scheduled(pod)
    if args.schedule is not None:
        if pod.is_pod_home:
            print("Pod Home chargers use --basic-mode instead of --schedule")
            return True, False
        print(f"Turning the schedule {args.schedule}")
        return True, await client.async_set_schedule(enabled=args.schedule == "on", pod=pod)
    return False, True


async def run(client, args):
    """Sign in, then show or change the first charger. Returns if it worked"""
    # Raises an error if the email or password is wrong. False means no chargers
    if not await client.async_credentials_verified():
        print("Signed in, but there is no charger on this account.")
        return False
    print("Signed in")

    pods = await client.async_get_all_pods()
    if args.charger:
        pods = [pod for pod in pods if pod.ppid == args.charger]
    if not pods:
        print("No charger found with that number.")
        return False
    pod = pods[0]
    await load_pod_home(client, pod)

    changed, worked = await change_charger(client, pod, args)
    if changed:
        print("Done. The charger can take a few minutes to act on it." if worked else "Nothing was changed.")
        return worked

    await show_account(client)
    await show_charger(client, pod)
    await show_charges(client)
    return True


async def main(email, password, args):
    """Run the example, explaining any error. Returns if it worked"""
    tokens = []
    # "async with" closes the connection when we are done
    async with PodPointClient(
        username=email,
        password=password,
        http_debug=args.debug,
        # Save the token somewhere safe, then pass it as refresh_token next time, and
        # the password is not sent again. It is as secret as a password
        on_refresh_token=tokens.append,
    ) as client:
        # The order matters: the first ones are special cases of those after them
        try:
            return await run(client, args)
        except MfaRequired:
            print("This account has two-factor authentication, which Pod Point do not allow here.")
            print("Set up the Pod Home app, then turn it off in the original Pod Point app.")
        except (AuthError, SessionError):
            print("Pod Point did not accept that email address and password.")
        except ApiServerError as error:
            wait = "a few minutes" if error.retry_after is None else f"{error.retry_after:.0f} seconds"
            print(f"Pod Point are busy or limiting requests. Try again in {wait}.")
        except ApiConnectionError:
            print("Could not reach Pod Point. Check your internet connection.")
        except APIError as error:
            print(f"Pod Point gave an unexpected reply: {error}")
    return False


def minutes(value):
    """A length for a boost: a day at most"""
    number = int(value)
    if not 1 <= number <= 1440:
        raise argparse.ArgumentTypeError("must be from 1 to 1440")
    return number


def parse(arguments=None):
    """Read the command line"""
    parser = argparse.ArgumentParser(
        description="Show your Pod Point charger, or change it with one of the options below.",
        epilog="Set PODPOINT_EMAIL and PODPOINT_PASSWORD, or you will be asked for them.",
    )
    parser.add_argument("--charger", metavar="PSL-123456", help="which charger to use, if you have more than one")
    parser.add_argument("--debug", action="store_true", help="show the requests which are sent, with personal details hidden")
    change = parser.add_mutually_exclusive_group()
    change.add_argument("--boost", type=minutes, metavar="MINUTES", help="charge now, for this long")
    change.add_argument("--stop-boost", action="store_true", help="end a boost early")
    change.add_argument("--smart-charging", choices=("on", "off"), help="let Pod Point choose when to charge")
    change.add_argument("--basic-mode", choices=("always-on", "scheduled"),
                        help="when to charge while smart charging is off (Pod Home chargers only)")
    change.add_argument("--schedule", choices=("on", "off"),
                        help="follow the schedule, or charge at any time (not for Pod Home chargers)")
    return parser.parse_args(arguments)


if __name__ == "__main__":
    options = parse()
    if options.debug:
        logging.basicConfig(level=logging.DEBUG)

    username = os.environ.get("PODPOINT_EMAIL") or input("Pod Point email: ")
    secret = os.environ.get("PODPOINT_PASSWORD") or getpass.getpass("Pod Point password: ")
    sys.exit(0 if asyncio.run(main(username, secret, options)) else 1)
