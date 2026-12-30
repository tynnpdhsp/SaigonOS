# SPDX-License-Identifier: Apache-2.0
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

from saigonos_core import ui
from saigonos_core.api import UNAUTHORIZED, UNAVAILABLE, User

SITE = "portal"
MINE = "SELECT name, title, color, logo FROM core.my_apps()"

router = APIRouter()
pages = APIRouter(include_in_schema=False)


class MyApp(BaseModel):
    name: str
    title: str
    url: str = Field(description="Đường dẫn tới giao diện của ứng dụng")
    logo: str | None = Field(description="Đường dẫn tới logo, có khi ứng dụng khai logo")
    color: str = Field(description="Màu chính của ứng dụng")


@router.get(
    "/me/apps",
    summary="Các ứng dụng mà người gọi có vai trò",
    description="Vai trò vừa gán trong Keycloak có hiệu lực ở đây sau tối đa một phút",
    responses=UNAUTHORIZED | UNAVAILABLE,
)
async def my_apps(request: Request, user: User) -> list[MyApp]:
    async with request.app.state.database.session(user) as connection:
        rows = await connection.fetch(MINE)
    return [
        MyApp(
            name=row["name"],
            title=row["title"],
            url=f"/apps/{row['name']}/",
            logo=f"/apps/{row['name']}/{ui.LOGO_FILE}" if row["logo"] else None,
            color=row["color"] or ui.COLOR,
        )
        for row in rows
    ]


@pages.api_route("/portal", methods=["GET", "HEAD"])
async def portal_root() -> Response:
    return RedirectResponse("/portal/", 308, ui.STRICT)


@pages.api_route("/portal/{path:path}", methods=["GET", "HEAD"])
async def portal_page(request: Request, path: str) -> Response:
    return ui.web_page(request, SITE, path)
