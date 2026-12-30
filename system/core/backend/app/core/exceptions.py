from fastapi import HTTPException, status


class Refusal(HTTPException):
    """Says why in both languages: the app shows its own (`detail_en`, app/factory.py). `field`: what was sent
    that it is about, so that a form says it there. `more`: what else the app needs with it (a `code`, for a caller
    that acts on this one refusal)."""

    def __init__(self, status_code: int, ar: str, en: str, field: str | None = None, **more):
        super().__init__(status_code=status_code, detail=ar)
        self.en = en
        self.field = field
        self.more = more

    @property
    def code(self) -> str | None:
        return self.more.get("code")


class NotFoundError(HTTPException):
    def __init__(self, detail: str = "Not found"):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


class ConflictError(HTTPException):
    def __init__(self, detail: str = "Conflict"):
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)


class BusinessError(HTTPException):
    def __init__(self, detail: str = "Business error"):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class ForbiddenError(HTTPException):
    def __init__(self, detail: str = "Forbidden"):
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
