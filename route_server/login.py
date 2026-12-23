"""One-off Garmin login, typed by the account owner. Only the token is kept."""
import os
import sys
import tempfile
from getpass import getpass

from garminconnect import Garmin

from .garmin import token_dir
from .sync import state_file


def save_token(client, data_dir):
    if not (client.client.di_token and client.client.di_refresh_token):
        sys.exit("Logged in, but Garmin gave no reusable token. Wait before trying again.")
    try:
        client.client.dump(str(token_dir(data_dir)))
    except OSError:
        sys.exit(f"Logged in, but no token could be written under {token_dir(data_dir)}.")


def main():
    data_dir = os.environ.get("DATA_DIR", "data")
    email = input("Garmin email: ").strip()
    client = Garmin(email, getpass("Garmin password (not shown): "),
                    prompt_mfa=lambda: input("MFA code: ").strip())
    try:
        # an empty folder: the typed account is used, even if an old token exists
        with tempfile.TemporaryDirectory() as empty:
            client.login(empty)
    except Exception as error:
        sys.exit(f"Login failed: {type(error).__name__}. Wait before trying again, "
                 "repeated logins get blocked.")
    save_token(client, data_dir)
    state_file(data_dir).unlink(missing_ok=True)  # synchronise right away
    print("Token saved. The server starts synchronising within a minute.")


if __name__ == "__main__":
    main()
