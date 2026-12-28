"""Reason codes for files the engine could not parse.

Messages are reason codes only: exception text can quote PDF content.
"""

NOT_PARSED_REASONS = ("no_text_layer", "unsupported_bank", "ambiguous_bank", "unreadable", "parser_error")


class NotParsed(Exception):
    def __init__(self, reason: str) -> None:
        assert reason in NOT_PARSED_REASONS
        super().__init__(reason)
        self.reason = reason
