from apps.workspaces.application.ports import Unavailable


def database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)
