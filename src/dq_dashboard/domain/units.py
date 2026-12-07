"""Field units that receive quality scores: enumerators and regions."""

from __future__ import annotations

from statistics import median

from .submission import Submission


class ScoredUnit:
    """Mixin for anything that carries a 0-100 quality score.

    The score starts as ``None`` and is set later by the QualityScorer. The setter rejects
    values outside 0-100, so no other code can store an invalid score.
    """

    def __init__(self) -> None:
        self.__quality_score: float | None = None

    @property
    def quality_score(self) -> float | None:
        return self.__quality_score

    @quality_score.setter
    def quality_score(self, value: float | None) -> None:
        if value is not None:
            value = float(value)
            if not 0 <= value <= 100:
                raise ValueError(f"quality score must be between 0 and 100, got {value}")
        self.__quality_score = value


class Enumerator(ScoredUnit):
    """A field interviewer and the submissions they made."""

    def __init__(self, enumerator_id: str, region: str | None = None, name: str | None = None):
        super().__init__()
        if not enumerator_id:
            raise ValueError("enumerator_id is required")
        self.__enumerator_id = str(enumerator_id)
        self.__region = region
        self.__name = name
        self.__submissions: list[Submission] = []

    @property
    def enumerator_id(self) -> str:
        return self.__enumerator_id

    @property
    def region(self) -> str | None:
        return self.__region

    @property
    def name(self) -> str | None:
        return self.__name

    @property
    def submissions(self) -> tuple[Submission, ...]:
        return tuple(self.__submissions)

    @property
    def n_submissions(self) -> int:
        return len(self.__submissions)

    @property
    def record_ids(self) -> list[str]:
        return [s.record_id for s in self.__submissions]

    @property
    def median_duration_minutes(self) -> float | None:
        durations = [d for s in self.__submissions if (d := s.duration_minutes) is not None]
        return median(durations) if durations else None

    def add_submission(self, submission: Submission) -> None:
        if submission.enumerator_id != self.__enumerator_id:
            raise ValueError(f"{submission.record_id} belongs to {submission.enumerator_id}, "
                             f"not {self.__enumerator_id}")
        self.__submissions.append(submission)

    def __repr__(self) -> str:
        return f"Enumerator({self.__enumerator_id!r}, submissions={self.n_submissions})"


class Region(ScoredUnit):
    """A survey region and the enumerators working in it."""

    def __init__(self, name: str) -> None:
        super().__init__()
        if not name:
            raise ValueError("region name is required")
        self.__name = str(name)
        self.__enumerators: dict[str, Enumerator] = {}

    @property
    def name(self) -> str:
        return self.__name

    @property
    def enumerators(self) -> tuple[Enumerator, ...]:
        return tuple(self.__enumerators[k] for k in sorted(self.__enumerators))

    @property
    def n_submissions(self) -> int:
        return sum(e.n_submissions for e in self.__enumerators.values())

    def add_enumerator(self, enumerator: Enumerator) -> None:
        if enumerator.region != self.__name:
            raise ValueError(f"{enumerator.enumerator_id} works in {enumerator.region}, "
                             f"not {self.__name}")
        self.__enumerators[enumerator.enumerator_id] = enumerator

    def enumerator(self, enumerator_id: str) -> Enumerator | None:
        return self.__enumerators.get(enumerator_id)

    def __repr__(self) -> str:
        return f"Region({self.__name!r}, enumerators={len(self.__enumerators)})"
