"""The public shape of field errors (Q-47)."""

from pydantic import BaseModel


class FieldError(BaseModel):
    """A field error without the input or validation context. Implements NFR-07 and NFR-15."""

    type: str
    loc: list[str | int]
    msg: str


class FieldErrorResponse(BaseModel):
    """The JSON body of a 422 response. Implements NFR-23."""

    detail: list[FieldError]
