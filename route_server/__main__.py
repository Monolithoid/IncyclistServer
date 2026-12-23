import logging
import os
import threading

from waitress import serve

from .app import create_app
from .demo import apply_demo
from .store import Store
from .sync import run_forever


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # the library's messages can quote URLs and responses: keep them out of the logs
    logging.getLogger("garminconnect").setLevel(logging.CRITICAL)

    data_dir = os.environ.get("DATA_DIR", "data")
    store = Store(data_dir)
    apply_demo(store, os.environ.get("DEMO_ROUTE", "false").lower() == "true")
    threading.Thread(target=run_forever, daemon=True, args=(
        # never under an hour, whatever is configured: Garmin blocks eager clients
        store, data_dir, max(1.0, float(os.environ.get("SYNC_HOURS") or 6)))).start()
    # listening on every interface is for the container network; no port is published
    serve(create_app(store), host=os.environ.get("HOST", "127.0.0.1"),
          port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
