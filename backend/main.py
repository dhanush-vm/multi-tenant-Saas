from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import administration, auth, invitations, organizations, resources
from .db import connect
from .organizations import TenantDenied
from .settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    app = FastAPI(title="CLOUD-05 Workspace API")
    app.state.settings = settings
    app.state.database_url = settings.database_url
    app.include_router(auth.router)
    app.include_router(organizations.router)
    app.include_router(invitations.router)
    app.include_router(resources.router)
    app.include_router(administration.router)

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        details = [{"loc": item["loc"], "type": item["type"]} for item in error.errors()]
        return JSONResponse({"detail": details}, status_code=422)

    @app.exception_handler(TenantDenied)
    def tenant_denied(request: Request, error: TenantDenied):
        with connect(request.app.state.database_url) as connection:
            connection.execute(
                """
                INSERT INTO audit_events (organization_id, actor_user_id, action, outcome, reason_code, request_id)
                VALUES (%s, %s, %s, 'denied', %s, %s)
                """,
                (error.session.active_organization_id, error.session.user_id, error.action, error.reason, uuid4()),
            )
        detail = "Not found" if error.code == 404 else "Forbidden"
        return JSONResponse({"detail": detail}, status_code=error.code)

    return app


app = create_app()
