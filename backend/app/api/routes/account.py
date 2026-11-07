"""The caller's own account (WBS-2.2, API contract in #22).

- POST /api/v1/account/delete  204; 422 for a wrong password; 403 for an administrator

The password goes in the body, never in the URL, so the operation is a POST.
"""

from fastapi import APIRouter, HTTPException, Response, status

from app.api.deps import CurrentUser, DbSession
from app.api.errors import field_error
from app.auth.passwords import verify_password
from app.auth.service import ROLE_ADMIN, delete_account
from app.schemas.auth import AccountDeletionRequest

router = APIRouter(prefix="/account", tags=["account"])

ADMIN_DELETION = "Administrator accounts are removed with the setup command, not through the app"
PASSWORD_INCORRECT = "Password is incorrect"  # noqa: S105 - a message, not a secret


@router.post(
    "/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my account and all my routes",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": ADMIN_DELETION},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "The password is wrong (`password_incorrect`) or the body is invalid"
        },
    },
)
def delete_my_account(body: AccountDeletionRequest, user: CurrentUser, db: DbSession) -> Response:
    """Delete the caller's account after the password is confirmed. Implements FR-17 and BR-08.

    A wrong password is a 422 on the password field, not a 401, so the frontend does not log
    the traveler out (Q-42).
    """
    if user.role == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ADMIN_DELETION)
    if not verify_password(user.password_hash, body.password):
        raise field_error("password", "password_incorrect", PASSWORD_INCORRECT)
    delete_account(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
