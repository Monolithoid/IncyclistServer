import os

from waitress import serve

from .app import create_app
from .demo import apply_demo
from .store import Store


def main():
    store = Store(os.environ.get("DATA_DIR", "data"))
    apply_demo(store, os.environ.get("DEMO_ROUTE", "false").lower() == "true")
    # listening on every interface is for the container network; no port is published
    serve(create_app(store), host=os.environ.get("HOST", "127.0.0.1"),
          port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
