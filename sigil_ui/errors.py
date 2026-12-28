class AppError(Exception):
    """An error that maps onto an HTTP status and a user readable message."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def not_found(what: str) -> AppError:
    return AppError(404, f'{what} not found')


def conflict(message: str) -> AppError:
    return AppError(409, message)


def bad_request(message: str) -> AppError:
    return AppError(400, message)


def invalid(message: str) -> AppError:
    return AppError(422, message)


def too_many(message: str) -> AppError:
    return AppError(429, message)


def too_large(message: str) -> AppError:
    return AppError(413, message)


def unauthorized(message: str = 'sign in to continue') -> AppError:
    return AppError(401, message)


def forbidden(message: str = 'you are not allowed to do that') -> AppError:
    return AppError(403, message)
