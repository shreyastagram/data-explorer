from ..config import setup_logging
from .consumer import consume

if __name__ == "__main__":
    setup_logging()
    consume()
