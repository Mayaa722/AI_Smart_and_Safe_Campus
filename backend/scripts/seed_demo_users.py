"""Creates the demo users, the demo webcam and the demo course. Run from the backend folder:

    python -m scripts.seed_demo_users
"""
import sys

from app.config import settings
from app.core.seed import MissingDemoPassword, seed_demo_users, seed_demo_wellbeing
from app.database import SessionLocal
from app.education.seed import seed_demo_course, seed_demo_work
from app.safety.seed import seed_demo_camera


def main() -> int:
    with SessionLocal() as db:
        try:
            report = seed_demo_users(db, settings)
            report.append(seed_demo_camera(db))
            report.append(seed_demo_course(db))
            report.append(seed_demo_work(db))
            report.append(seed_demo_wellbeing(db))
        except MissingDemoPassword as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
    print(f"Database: {settings.database_name}")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
