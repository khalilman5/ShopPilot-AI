class CreativeError(Exception):
    def __init__(self, status: int, message: str, headers: dict[str, str] | None = None):
        self.headers = headers or {}
        self.status = status
        super().__init__(message)
