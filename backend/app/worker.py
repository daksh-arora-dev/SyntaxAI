"""Keep the existing python -m app.worker command available."""
from .workers.background_worker import start

if __name__ == "__main__":
    start()
