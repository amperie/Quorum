class StorageError(Exception):
    """Safe, backend-independent error without connection credentials."""


class NotFound(StorageError):
    pass


class Conflict(StorageError):
    pass


class InvalidQuery(StorageError):
    pass


class UnsupportedCapability(StorageError):
    pass


class DependencyConflict(Conflict):
    pass


class Unavailable(StorageError):
    pass


class IntegrityError(StorageError):
    pass


class DeletionBlocked(StorageError):
    pass


class AccessDenied(StorageError):
    pass
