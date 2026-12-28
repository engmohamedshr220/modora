class LegalError(Exception):
    pass


class LegalNotFound(LegalError):
    pass


class LegalPermissionDenied(LegalError):
    pass


class LegalEntitlementRequired(LegalError):
    pass


class InvalidLegalInput(LegalError):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("Invalid legal input.")
        self.errors = list(errors)


class InvalidCaseTransition(LegalError):
    pass


class InvalidDocumentTransition(LegalError):
    pass


class InvalidTaskTransition(LegalError):
    pass


class LegalPreconditionRequired(LegalError):
    pass


class LegalPreconditionFailed(LegalError):
    pass


class DocumentPayloadTooLarge(LegalError):
    pass


class DocumentUnsupportedMediaType(LegalError):
    pass


class LegalRateLimited(LegalError):
    def __init__(self, retry_after: int | None = None):
        super().__init__("Rate limited.")
        self.retry_after = retry_after


class LegalUnavailable(LegalError):
    pass
