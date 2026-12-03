"""Rögzített adatok és kézzel levezetett elvárt tervezési eredmények."""

from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal

import pytest

from backend.services.planning import (
    DeadlineLoad,
    PlanningTask,
    WorkloadAnalysis,
    analyze_workload,
    calculate_available_hours,
    order_tasks,
)

REFERENCE = date(2026, 10, 17)
DEADLINE = date(2026, 10, 21)


@pytest.mark.parametrize(
    ("hours", "shortage"),
    [(8, 0), (10, 0), (13, 3), (0, 0)],
    ids=["fits", "exact-capacity", "overloaded", "zero-work"],
)
def test_workload_against_five_days_capacity(hours, shortage):
    """Öt nap × napi két óra = tíz óra, határesetnél még nincs hiány."""
    task = PlanningTask(1, DEADLINE, hours)

    result = analyze_workload([task], 2, REFERENCE)

    assert result == WorkloadAnalysis(
        ordered_tasks=(task,),
        overdue_tasks=(),
        deadlines=(DeadlineLoad(DEADLINE, Decimal(hours), Decimal(10), Decimal(shortage), Decimal(hours)),),
    )


def test_ordering_and_analysis_preserve_inputs():
    """Első a korábbi határidő, majd fontosság és ID; a kész feladat kimarad."""
    tasks = [
        PlanningTask(4, DEADLINE, 2, importance=1),
        PlanningTask(3, DEADLINE, 2, importance=3),
        PlanningTask(2, DEADLINE, 2, importance=3),
        PlanningTask(1, REFERENCE, 1),
        PlanningTask(5, REFERENCE, 100, is_completed=True),
    ]
    original = deepcopy(tasks)

    ordered = order_tasks(tasks)
    first = analyze_workload(tasks, 2, REFERENCE)
    second = analyze_workload(tasks, 2, REFERENCE)

    assert [task.task_id for task in ordered] == [1, 2, 3, 4]
    assert first.ordered_tasks == ordered
    assert tasks == original
    assert first == second


def test_overdue_work_is_separate_and_equal_deadlines_are_grouped():
    """A lejárt három óra kimarad; ma öt, holnapig összesen hat óra kell."""
    overdue = PlanningTask(1, date(2026, 10, 16), 3)
    tasks = [
        PlanningTask(3, REFERENCE, 3),
        overdue,
        PlanningTask(2, REFERENCE, 2),
        PlanningTask(4, date(2026, 10, 18), 1),
    ]

    result = analyze_workload(tasks, 2, REFERENCE)

    assert result.overdue_tasks == (overdue,)
    assert [task.task_id for task in result.ordered_tasks] == [2, 3, 4]
    assert result.deadlines == (
        DeadlineLoad(REFERENCE, Decimal(5), Decimal(2), Decimal(3), Decimal(5)),
        DeadlineLoad(date(2026, 10, 18), Decimal(6), Decimal(4), Decimal(2), Decimal(1)),
    )
    assert analyze_workload([overdue], 2, REFERENCE) == WorkloadAnalysis((), (overdue,), ())


@pytest.mark.parametrize("tasks", [[], [PlanningTask(1, DEADLINE, 9, is_completed=True)]])
def test_no_pending_tasks_produce_empty_analysis(tasks):
    assert analyze_workload(tasks, 2, REFERENCE) == WorkloadAnalysis((), (), ())


@pytest.mark.parametrize(
    ("deadline", "expected"),
    [
        (date(2026, 10, 16), Decimal(0)),
        (REFERENCE, Decimal("1.5")),
        (date(2026, 10, 18), Decimal(3)),
        (DEADLINE, Decimal("7.5")),
    ],
)
def test_available_hours_include_both_days_and_weekends(deadline, expected):
    assert calculate_available_hours(REFERENCE, deadline, 1.5) == expected


def test_fractional_hours_have_no_binary_rounding_shortage():
    """0,1 + 0,2 pontosan 0,3, ezért a napi kapacitás elegendő."""
    tasks = [PlanningTask(1, REFERENCE, 0.1), PlanningTask(2, REFERENCE, 0.2)]

    result = analyze_workload(tasks, 0.3, REFERENCE)

    assert result.deadlines == (
        DeadlineLoad(REFERENCE, Decimal("0.3"), Decimal("0.3"), Decimal(0), Decimal("0.3")),
    )


@pytest.mark.parametrize("capacity", [0, -1, float("nan"), float("inf"), True, "2"])
def test_invalid_capacity_is_rejected_even_without_tasks(capacity):
    with pytest.raises(ValueError):
        analyze_workload([], capacity, REFERENCE)


@pytest.mark.parametrize("hours", [-1, float("nan"), float("inf"), False, "3"])
def test_invalid_work_hours_are_rejected(hours):
    with pytest.raises(ValueError):
        PlanningTask(1, DEADLINE, hours)


@pytest.mark.parametrize(
    "changes",
    [
        {"task_id": 0}, {"task_id": True}, {"importance": 0},
        {"importance": 1.5}, {"is_completed": "false"},
        {"deadline": datetime(2026, 10, 21)},
    ],
)
def test_invalid_task_fields_are_rejected(changes):
    fields = {"task_id": 1, "deadline": DEADLINE, "remaining_hours": 2}
    with pytest.raises(ValueError):
        PlanningTask(**(fields | changes))


def test_duplicate_ids_are_rejected_even_for_completed_tasks():
    tasks = [PlanningTask(1, DEADLINE, 1), PlanningTask(1, DEADLINE, 2, is_completed=True)]
    with pytest.raises(ValueError, match="egyedinek"):
        analyze_workload(tasks, 2, REFERENCE)


def test_reference_must_be_calendar_date():
    with pytest.raises(ValueError, match="Naptári dátum"):
        analyze_workload([], 2, datetime(2026, 10, 17))
