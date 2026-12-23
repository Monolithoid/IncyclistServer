"""The public API: GET only, anything unknown is a 404."""
import json
from urllib.parse import parse_qs

CORS = [("Access-Control-Allow-Origin", "*")]


def create_app(store):
    def lookup(path, query):
        if path == "/":
            kind = parse_qs(query).get("type", [None])[0]
            if kind == "video":
                return []
            if kind == "route":
                return store.descriptions()
            return None
        route = store.get(path[1:])
        return None if route is None or route.get("isDeleted") else route

    def app(environ, start_response):
        method = environ["REQUEST_METHOD"]
        if method == "OPTIONS":  # CORS preflight: Incyclist sends its own headers
            start_response("204 No Content", CORS + [
                ("Access-Control-Allow-Methods", "GET"),
                ("Access-Control-Allow-Headers", "*"),
            ])
            return [b""]

        found = None
        if method == "GET":
            found = lookup(environ.get("PATH_INFO") or "/", environ.get("QUERY_STRING", ""))
        status = "404 Not Found" if found is None else "200 OK"
        body = json.dumps({"error": "not found"} if found is None else found).encode()
        start_response(status, CORS + [
            ("Content-Type", "application/json"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-cache"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]

    return app
