"""Walk through the Pod Point client. Read-only unless --write is given."""
import argparse
import asyncio
import getpass
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from podpointclient.client import PodPointClient


async def main(username: str, password: str, http_debug: bool = False, write: bool = False):
    # Create the client inside the running event loop. Its session is closed when we are done
    async with PodPointClient(username=username, password=password, http_debug=http_debug) as client:
        # Verify credentials work
        verified = await client.async_credentials_verified()
        print(f"Credentials verified: {verified}")
        print(f"  Token expiry: {client.auth.access_token_expiry}")

        # Get user information
        print("Getting user details")
        user = await client.async_get_user()
        print(f"  Account balance {user.account.balance}p")

        print("Getting pods")
        # Get all pods for a user
        pods = await client.async_get_all_pods()
        print(f"  Found {len(pods)} pod(s).")
        if not pods:
            return

        # Select one to look at
        pod = pods[0]
        print(f"Selecting first pod: {pod.ppid}")

        # Get firmware information for the pod
        print(f"Getting firmware data for {pod.ppid}")
        for firmware in await client.async_get_firmware(pod=pod):
            print(f"  Serial: {firmware.serial_number}")
            print(f"  Update available: {firmware.update_available}")

        # Print last charge energy use
        print("Getting last charge")
        for charge in await client.async_get_charges(perpage=1, page=1):
            print(f"  kW charged: {charge.kwh_used}")

        # Get charge override
        print(f"Getting charge override for pod {pod.ppid}")
        override = await client.async_get_charge_override(pod=pod)
        print(f"  Override ends at: {override.ends_at if override else 'no override'}")

        # Get connectivity status
        print(f"Getting connectivity status for pod {pod.ppid}")
        connectivity = await client.async_get_connectivity_status(pod=pod)
        if connectivity and connectivity.evses:
            state = connectivity.evses[0].connectivity_state
            print(f"  Connectivity status: {state.connectivity_status}")
            print(f"  Last message at: {state.last_message_at}")

        # These change the settings of a real charger, so only run when asked to
        if write:
            # Update schedule to disabled (allow charging at any time)
            print(f"Enabling charging for {pod.ppid}")
            await client.async_set_schedule(enabled=False, pod=pod)

            # Set charge override
            print(f"Setting 'Charge now' for pod {pod.ppid}")
            override = await client.async_set_charge_override(pod=pod, hours=1)
            print(f"  Override until: {override.ends_at if override else 'unknown'}")

            # Delete override
            print(f"Deleting 'Charge now' for pod {pod.ppid}")
            await client.async_delete_charge_override(pod=pod)
            print("  Done")

        # Expire token and exchange a refresh
        print("Expiring token and refreshing...")
        client.auth.access_token_expiry = datetime.now(timezone.utc) - timedelta(minutes=10)
        updated = await client.auth.async_update_access_token()
        print(f"  Token updated? {updated} - New expiry: {client.auth.access_token_expiry}")

        # Get user information again
        print("Getting user details with new token")
        user = await client.async_get_user()
        print(f"  Account balance {user.account.balance}p")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run the example provided in the Readme to verify functionality. "
                    "Set PODPOINT_EMAIL and PODPOINT_PASSWORD, or you will be asked for them.")
    parser.add_argument("-d", "--debug", action="store_true", help="Enable HTTP debugging")
    parser.add_argument("--write", action="store_true",
                        help="Also change the schedule and charge override of your first charger")
    args = parser.parse_args()

    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    print("-- Pod Point client test script --")

    email = os.environ.get("PODPOINT_EMAIL") or input("Pod Point email: ")
    secret = os.environ.get("PODPOINT_PASSWORD") or getpass.getpass("Pod Point password: ")

    start = time.perf_counter()
    asyncio.run(main(username=email, password=secret, http_debug=args.debug, write=args.write))

    print("")
    elapsed = time.perf_counter() - start
    print(f"Script executed in {elapsed:0.2f} seconds")
