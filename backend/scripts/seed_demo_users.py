"""Creates the demo users and the demo webcam. Run from the backend folder:

    python -m scripts.seed_demo_users
"""
import sys

from app.config import settings
from app.core.seed import MissingDemoPassword, seed_demo_users
from app.database import SessionLocal
from app.safety.seed import seed_demo_camera


def main() -> int:
    with SessionLocal() as db:
        try:
            report = seed_demo_users(db, settings)
            report.append(seed_demo_camera(db))
        except MissingDemoPassword as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
    print(f"Database: {settings.database_name}")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
