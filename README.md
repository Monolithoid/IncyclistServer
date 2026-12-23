# IncyclistServer

Self-hosted route server for Incyclist, fed from Garmin Connect: your courses and your
outdoor bike rides of the last 12 months, refreshed every `SYNC_HOURS` (default 6).

**Everything the server holds is public**: the API has no authentication, because
Incyclist sends none.

## Run

```sh
pip install -r requirements-dev.txt
DEMO_ROUTE=true python -m route_server   # http://127.0.0.1:8000/?type=route
pytest
```

## Deploy

`compose.yaml` publishes no port. Put a reverse proxy with HTTPS in front of port 8000
of the `route-server` service (with Coolify: give the service a domain ending in that
port). Then in Incyclist: Settings > Routes > add a route server, with that address.

Data lives in a named volume. To keep it in a host folder instead, create the folder,
give it to the container user (`chown 10001 <folder>`) and set `DATA_PATH` to its
absolute path.

A course or ride removed from Garmin is erased after two synchronisations have missed it.

## Connect to Garmin

Once deployed, open a terminal in the container and run:

```sh
python -m route_server.login
```

It asks for your email, password and MFA code, and keeps only a token, in the data
folder. Anyone who can read that folder can access your Garmin account. The connection
uses an unofficial library, [python-garminconnect](https://github.com/cyberjunky/python-garminconnect).

To try the server without Garmin, set `DEMO_ROUTE=true` (a made-up loop). Any new `ports:` or `network_mode: host`
must be declared in `.exposed-ports.allow` with its reason.
