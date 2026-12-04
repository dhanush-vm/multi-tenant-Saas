import getpass
import os
from uuid import NAMESPACE_URL, uuid5

from .auth import passwords
from .db import connect
from .settings import Settings


def demo_id(resource: str):
    return uuid5(NAMESPACE_URL, f"cloud05-local-demo/{resource}")


def seed_demo(database_url: str, password: str) -> None:
    if not 12 <= len(password) <= 128:
        raise ValueError("Use a demo password between 12 and 128 characters")

    owner_a, owner_b, member_a, switcher = [demo_id(f"user/{name}") for name in ("owner-a", "owner-b", "member-a", "switcher")]
    company_a, company_b = demo_id("company-a"), demo_id("company-b")
    project_a, project_b = demo_id("project-a"), demo_id("project-b")
    with connect(database_url) as db, db.transaction(), db.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO users (id, email, password_hash) VALUES (%s, %s, %s) ON CONFLICT (id) DO NOTHING",
            [
                (user_id, email, passwords.hash(password))
                for user_id, email in (
                    (owner_a, "cloud05.a.owner@example.com"),
                    (owner_b, "cloud05.b.owner@example.com"),
                    (member_a, "cloud05.a.member@example.com"),
                    (switcher, "cloud05.switcher@example.com"),
                )
            ],
        )
        cursor.executemany(
            "INSERT INTO organizations (id, name) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
            [(company_a, "Company A"), (company_b, "Company B")],
        )
        cursor.executemany(
            """
            INSERT INTO memberships (organization_id, user_id, role) VALUES (%s, %s, %s)
            ON CONFLICT (organization_id, user_id) DO NOTHING
            """,
            [
                (company_a, owner_a, "owner"), (company_b, owner_b, "owner"),
                (company_a, member_a, "member"), (company_a, switcher, "admin"), (company_b, switcher, "member"),
            ],
        )
        cursor.executemany(
            "INSERT INTO projects (id, organization_id, name, description) VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
            [
                (project_a, company_a, "Website Launch", "Prepare the public launch for Company A."),
                (project_b, company_b, "Inventory Upgrade", "Track Company B's internal inventory work."),
            ],
        )
        cursor.executemany(
            """
            INSERT INTO tasks (id, organization_id, project_id, title, status) VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            [
                (demo_id("task-a"), company_a, project_a, "Review launch checklist", "in_progress"),
                (demo_id("task-b"), company_b, project_b, "Check incoming stock", "todo"),
            ],
        )


if __name__ == "__main__":
    settings = Settings.from_environment()
    demo_password = os.getenv("DEMO_PASSWORD") or getpass.getpass("Password for the four local demo accounts: ")
    try:
        seed_demo(settings.database_url, demo_password)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print("Ready to use the four demo accounts with Company A and Company B.")
