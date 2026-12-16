"""Local development poller. Production uses Celery worker and beat."""

import asyncio

from sqlalchemy.exc import SQLAlchemyError

from . import log, scan


async def main():
    cycle = 0
    while True:
        try:
            await scan()
            if cycle % 60 == 0:
                await scan(True)
        except SQLAlchemyError as exc:
            log.warning("scan_failed", category=type(exc).__name__)
        await asyncio.sleep(5)
        cycle += 1


if __name__ == "__main__":
    asyncio.run(main())
