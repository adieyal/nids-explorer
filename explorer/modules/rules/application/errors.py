from __future__ import annotations


class RuleTimeout(Exception):
    """Counting the people a rule selects took longer than its time limit and was stopped."""

    def __init__(self, seconds: float) -> None:
        super().__init__(f'counting stopped after {seconds:g} s')
        self.seconds = seconds
