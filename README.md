# IncyclistServer

Self-hosted route server for Incyclist, fed from Garmin Connect: the outdoor bike rides you
marked as favourite there, however old. A ride shows up a few minutes after you mark it as
favourite (checked every `SYNC_MINUTES`, default 15), next time Incyclist loads its routes.
Remove the favourite (or the ride) and it is erased from the server about half an hour later
(a day if most of your rides disappear at once).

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

## Connect to Garmin

Create a key on [Garmin Connect](https://connect.garmin.com/app/settings/personalApiToken)
(Garmin's official [Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api),
for your own data) and set it as the secret `GARMIN_API_KEY` where you deploy. The key is
valid for one year at most: renew it when Garmin emails you.

Courses saved in Garmin Connect are not available through this API: see below.

## Add a route by hand

Put a GPX file in the `import` folder of the data folder. It shows up within a minute,
named after the file, and goes away when you remove the file. These routes are public
like the others. With `DATA_PATH`, that is `<DATA_PATH>/import/`; with the named volume:
`docker cp "My route.gpx" <container>:/data/import/`.

To try the server without Garmin, set `DEMO_ROUTE=true` (a made-up loop). Any new `ports:` or `network_mode: host`
must be declared in `.exposed-ports.allow` with its reason.

## License

[MIT](LICENSE)
