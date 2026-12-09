from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

CAREERS_ORIGINS = ["https://adverseindia.com", "https://carriers.adverseindia.com"]


class CareersCORSMiddleware:
    def __init__(self, app: ASGIApp, app_origins: list[str], public_paths: tuple[str, ...]):
        self.public_paths = public_paths
        self.app_cors = CORSMiddleware(
            app,
            allow_origins=app_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        self.careers_cors = CORSMiddleware(
            app,
            allow_origins=[*app_origins, *CAREERS_ORIGINS],
            allow_methods=["GET", "HEAD", "POST"],
            allow_headers=["Content-Type"],
            expose_headers=["Retry-After"],
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and any(
            scope["path"] == path or scope["path"].startswith(f"{path}/")
            for path in self.public_paths
        ):
            await self.careers_cors(scope, receive, send)
        else:
            await self.app_cors(scope, receive, send)
