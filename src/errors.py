from fastapi import HTTPException, status


class NexusException(HTTPException):
    """Base for all Nexuscore exceptions."""
    pass


class NotFound(NexusException):
    def __init__(self, resource: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "resource": resource.lower(),
                "message": f"{resource} not found."
            }
        )


class BadRequest(NexusException):
    def __init__(self, message: str = "Bad request"):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "bad_request",
                "message": message
            }
        )


class AlreadyExists(NexusException):
    def __init__(self, resource: str):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "already_exists",
                "resource": resource.lower(),
                "message": f"{resource} already exists."
            }
        )


class InsufficientPermissions(NexusException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "insufficient_permissions",
                "message": "You do not have permission to perform this action."
            }
        )


class InvalidCredentials(NexusException):
    def __init__(self, authenticate_value: str = "Bearer"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_credentials",
                "message": "Could not validate credentials."
            },
            headers={"WWW-Authenticate": authenticate_value}
        )


class TokenExpired(NexusException):
    def __init__(self, authenticate_value: str = "Bearer"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "token_expired",
                "message": "The access token has expired."
            },
            headers={"WWW-Authenticate": authenticate_value}
        )


class MissingScope(NexusException):
    def __init__(self, scope: str, authenticate_value: str = "Bearer"):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "missing_scope",
                "scope": scope,
                "message": f"Missing required scope: {scope}."
            },
            headers={"WWW-Authenticate": authenticate_value}
        )


class GuildScopedTokenRequired(NexusException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "guild_scoped_token_required",
                "message": "This endpoint requires a guild-scoped token. Request a new token with a guild_id specified."
            }
        )

class ProgressFinished(NexusException):
    def __init__(self, progress_status: str):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "progress_finished",
                "status": progress_status,
                "message": f"This quest progress is already {progress_status} and can no longer be updated."
            }
        )

class CommandFinished(NexusException):
    def __init__(self, command_status: str):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "command_finished",
                "status": command_status,
                "message": f"The result of this command is already {command_status} and can't be changed."
            }
        )
