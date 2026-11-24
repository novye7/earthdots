class Problem(Exception):
    """A user-facing failure: a stable code for the UI to translate, plus an English message."""

    def __init__(self, code: str, message: str, status: int = 409, **params):
        super().__init__(message)
        self.code, self.message, self.status, self.params = code, message, status, params

    def payload(self) -> dict:
        return {"detail": self.message, "code": self.code, "params": self.params}
