"""Errors raised when a page can't be fetched, so failures don't look like empty results."""


class AmzPyError(Exception):
    """Base class for AmzPy errors."""

    def __init__(self, message: str):
        super().__init__(message)
        self.partial_results = []  # products from earlier search pages


class AmazonBlockedError(AmzPyError):
    """Amazon sent a CAPTCHA, throttled the request, or sent a page without the expected content."""


class AmazonRequestError(AmzPyError):
    """The request failed: network error or an HTTP error status."""
