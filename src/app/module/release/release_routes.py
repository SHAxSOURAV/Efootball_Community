from __future__ import annotations

from fastapi import APIRouter, Depends

from src.app.middleware.auth import auth
from src.app.middleware.limiter import create_limiter
from src.app.middleware.validate_request import validate_request
from src.app.module.release import release_controller
from src.app.module.release.release_validation import ReleaseValidation
from src.config import config

admin_only = [Depends(auth(config.auth_level.admin))]
app_version_limiter = create_limiter(
    window_ms=5 * 60 * 1000,
    limit=60,
    name="app_version_check",
)

# Mounted at /api/v1/app-version
api_router = APIRouter()
api_router.add_api_route(
    "",
    release_controller.get_app_version,
    methods=["GET"],
    dependencies=[Depends(app_version_limiter)],
    summary="Check latest active app release for platform",
)
api_router.add_api_route(
    "/",
    release_controller.get_app_version,
    methods=["GET"],
    dependencies=[Depends(app_version_limiter)],
    include_in_schema=False,
)

# Mounted at /api/v1/admin/releases
admin_router = APIRouter()
admin_router.add_api_route(
    "/upload-url",
    release_controller.create_upload_url,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReleaseValidation.create_upload_url)),
    ],
    summary="Generate presigned PUT URL for direct APK upload",
)
admin_router.add_api_route(
    "/",
    release_controller.admin_list_releases,
    methods=["GET"],
    dependencies=admin_only,
    summary="List app releases for admin dashboard",
)
admin_router.add_api_route(
    "/",
    release_controller.admin_create_release,
    methods=["POST"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReleaseValidation.create_release)),
    ],
    summary="Save app release metadata after upload",
)
admin_router.add_api_route(
    "/{id}",
    release_controller.admin_update_release,
    methods=["PATCH"],
    dependencies=[
        *admin_only,
        Depends(validate_request(ReleaseValidation.update_release)),
    ],
    summary="Update release metadata or toggle active status",
)
admin_router.add_api_route(
    "/{id}",
    release_controller.admin_delete_release,
    methods=["DELETE"],
    dependencies=admin_only,
    summary="Delete app release and remove stored binary",
)
