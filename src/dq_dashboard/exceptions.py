"""Custom exceptions for the survey data quality system."""


class DQError(Exception):
    """Base class for all errors raised by the dashboard."""


class InvalidFileError(DQError):
    """Raised when an uploaded file is missing, unreadable or in an unsupported format."""


class RuleConfigError(DQError):
    """Raised when rules.yaml contains an unknown rule type or invalid parameters."""
