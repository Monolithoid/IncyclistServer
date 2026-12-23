import logging
import os
import threading

from waitress import serve

from .app import create_app
from .demo import apply_demo
from .store import Store
from .sync import MIN_MINUTES, run_forever


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # the library logs every request it makes, activity ids included
    logging.getLogger("garmin_personal_api").setLevel(logging.ERROR)

    data_dir = os.environ.get("DATA_DIR", "data")
    store = Store(data_dir)
    apply_demo(store, os.environ.get("DEMO_ROUTE", "false").lower() == "true")
    # never too eager, whatever is configured
    minutes = max(MIN_MINUTES, float(os.environ.get("SYNC_MINUTES") or 15))
    threading.Thread(target=run_forever, daemon=True, args=(
        store, data_dir, os.environ.get("GARMIN_API_KEY", "").strip(), minutes)).start()
    # listening on every interface is for the container network; no port is published
    serve(create_app(store), host=os.environ.get("HOST", "127.0.0.1"),
          port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
