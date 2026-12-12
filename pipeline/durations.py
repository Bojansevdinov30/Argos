"""Durations: how long a Contract runs, as signed and as an Annex changes it.

Contract and Annex records give a duration the same way, in OtherDetails:
AgreementDurationMonths, AgreementDurationDays, AgreementDurationYears,
AgreementStartDate and AgreementEndDate, each filled or not as the Buyer chose. In 529
Contract records and 36 Annex records of December 2026, the years were never filled;
they count as twelve months each where the months aren't given.

An Annex's duration is the one it sets, as the Buyer entered it. Most Buyers entered
the whole new duration (notice 19893/2025's Annex: 15 months, from the day the Contract
was signed, 10 December 2025, to 10 March 2027), but some only the extension (06174/2026:
1 month, from 20 November to 20 December 2026, for a Contract signed in May). So the
change is measured only where it can't mislead:
- where the Contract and the Annex both give an end date, as the days between them,
  whatever their sign: an end date is the same whether the Buyer entered the whole
  duration or the extension;
- else in months, or else in days, where both give that measure, and only when the
  Annex gives more: fewer is most likely just the extension.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from pipeline.reading import portal_date, whole_number


@dataclass(frozen=True)
class Duration:
    """A duration, with as much of it as a record gives."""

    months: int | None = None
    days: int | None = None
    starts_on: date | None = None
    ends_on: date | None = None

    @classmethod
    def of_row(cls, row: Any) -> "Duration":
        """The duration a contract or annex row holds in its columns."""
        return cls(row.duration_months, row.duration_days, row.starts_on, row.ends_on)

    def columns(self) -> dict[str, Any]:
        """The duration as the columns of the contract and annex tables name it."""
        return {
            "duration_months": self.months,
            "duration_days": self.days,
            "starts_on": self.starts_on,
            "ends_on": self.ends_on,
        }


@dataclass(frozen=True)
class Change:
    """How much longer a Contract runs after an Annex, where that is known."""

    months: int | None = None
    days: int | None = None


def duration(details: object) -> Duration:
    """The duration a record's OtherDetails give."""
    if not isinstance(details, dict):
        return Duration()
    years = _positive(details.get("AgreementDurationYears"))
    months = _positive(details.get("AgreementDurationMonths"))
    return Duration(
        months=months if months is not None or years is None else years * 12,
        days=_positive(details.get("AgreementDurationDays")),
        starts_on=portal_date(details.get("AgreementStartDate")),
        ends_on=portal_date(details.get("AgreementEndDate")),
    )


def change(signed: Duration, annexed: Duration) -> Change:
    """How much longer the Contract runs with the Annex's duration than as signed."""
    if signed.ends_on is not None and annexed.ends_on is not None:
        return Change(days=(annexed.ends_on - signed.ends_on).days)
    if signed.months is not None and annexed.months is not None:
        return Change(months=_more(annexed.months - signed.months))
    if signed.days is not None and annexed.days is not None:
        return Change(days=_more(annexed.days - signed.days))
    return Change()


def _more(difference: int) -> int | None:
    return difference if difference > 0 else None


def _positive(value: object) -> int | None:
    """A positive whole number (`pipeline.reading.whole_number`); zero is no figure."""
    number = whole_number(value)
    return number if number is not None and number > 0 else None
