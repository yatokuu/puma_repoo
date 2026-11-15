"""Maintenance commands:  python -m bot.cli import path/to/file.xlsx"""

import asyncio
import sys
from pathlib import Path

from bot import db as database
from bot.config import Settings
from bot.importer import import_file


async def run_import(path: Path) -> None:
    settings = Settings()
    engine, factory = database.make_engine(settings)
    await database.init_db(engine)
    result = await import_file(factory, path)
    await engine.dispose()
    problems = result.pop("problems")
    print(result)
    if problems:
        print(f"{len(problems)} rows skipped (invalid box or article):")
        for p in problems[:20]:
            print("  ", p)


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "import":
        asyncio.run(run_import(Path(sys.argv[2])))
    else:
        raise SystemExit("usage: python -m bot.cli import <file.xlsx>")


if __name__ == "__main__":
    main()
