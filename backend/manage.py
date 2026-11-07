"""Management commands, run from the repository root (BR-08):

    uv run python backend/manage.py create-admin   # reads ADMIN_EMAIL and ADMIN_PASSWORD
    uv run python backend/manage.py remove-admin   # reads ADMIN_EMAIL

Like `migrations/env.py`, this file puts `backend/` on the import path, so the command runs from
the repository root and reads the root `.env`. In the Docker image: `python backend/manage.py ...`.
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.admin_setup import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
