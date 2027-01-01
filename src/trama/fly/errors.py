"""The error of the server package: a snapshot or a setting the server refuses."""


class ServerError(ValueError):
    """A snapshot that cannot be published, or a server setting that is missing or wrong."""
