# IncyclistServer

Self-hosted route server for Incyclist, fed from Garmin Connect. Work in progress:
for now it only serves a made-up demo loop.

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

Set `DEMO_ROUTE=false` to remove the demo loop. Any new `ports:` or `network_mode: host`
must be declared in `.exposed-ports.allow` with its reason.
