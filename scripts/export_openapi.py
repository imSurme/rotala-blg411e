"""Write the API's OpenAPI description for the frontend's generated types (WBS-10.2, #99, R-05).

Usage, in `frontend/` (the usual way, which also regenerates the types):

    npm run api-types

or only the description, from the repository root:

    uv run python scripts/export_openapi.py [output]

The description comes from `create_app().openapi()` with the default settings, so it needs no
database and does not depend on `.env` or the environment. Importing `app.main` still builds the
serving app from them, though, so settings the API cannot start with (e.g. `ENVIRONMENT=staging`
without `JWT_SECRET_KEY`) stop the export as well. The default output is
`frontend/src/api/openapi.json`, which is committed; openapi-typescript turns it into
`frontend/src/api/schema.d.ts`. Tests compare each file with what it is made from, so CI fails
while either is out of date, and `npm run typecheck` fails while the frontend uses a field the
API no longer has or lacks one it requires. The description includes the API's version, so it
changes with a release.
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

COMMITTED_DESCRIPTION = REPO_ROOT / "frontend" / "src" / "api" / "openapi.json"


def openapi_text() -> str:
    """The API's OpenAPI description as the committed file holds it: indented JSON, final newline.

    The settings are the defaults, read neither from `.env` nor from the environment, so every
    developer's export equals CI's (`APP_NAME`, for example, would change the title). Implements
    the generated contract of WBS-10.2 (#99) for NFR-23.
    """
    document = create_app(Settings.model_construct()).openapi()
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the API's OpenAPI description.")
    parser.add_argument(
        "output",
        nargs="?",
        type=Path,
        default=COMMITTED_DESCRIPTION,
        help="file to write (default: frontend/src/api/openapi.json)",
    )
    args = parser.parse_args(argv)
    args.output.write_text(openapi_text(), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
