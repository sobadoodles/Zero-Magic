"""Framework-free errors for the business layer (ADR-001 three tiers).

Services raise these; only the router tier translates them to HTTP. Nothing
below presentation imports FastAPI, so the rules can be unit-tested without a
request and reused by the runner/worker too.
"""


class DomainError(Exception):
    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(DomainError):
    status = 404


class Forbidden(DomainError):
    status = 403


class Conflict(DomainError):
    status = 409


class InvalidInput(DomainError):
    status = 422
