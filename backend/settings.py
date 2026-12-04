import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql://cloud05:cloud05@localhost:5432/cloud05"
    secure_cookies: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    invitation_url: str = "http://localhost:5173/accept-invitation"

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            secure_cookies=os.getenv("SECURE_COOKIES", "true").lower() != "false",
            smtp_host=os.getenv("SMTP_HOST", cls.smtp_host),
            smtp_port=int(os.getenv("SMTP_PORT", str(cls.smtp_port))),
            invitation_url=os.getenv("INVITATION_URL", cls.invitation_url),
        )
