class BudgetError(Exception):
    """사용자에게 원인과 해결 방법을 안내할 수 있는 오류."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.hint = hint
