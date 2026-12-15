"""Tiszta, adatbázistól és órától független terhelésszámítás.

A dátumok a felhasználó helyi naptári napjai. A referencia napja és a
határidő napja is teljes tanulási napnak számít. A hívó végzi az időzóna
szerinti dátumképzést; ez a modul nem olvassa az aktuális időt.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import Iterable


def _hours(value: Decimal | int | float) -> Decimal:
    """Alakíts véges, nemnegatív óraszámot decimális értékké."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        raise ValueError("Az óraszámnak számnak kell lennie.")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Érvénytelen óraszám.") from None
    if not result.is_finite() or result < 0:
        raise ValueError("Az óraszámnak végesnek és nemnegatívnak kell lennie.")
    return result


def _validate_date(value: date) -> None:
    """Csak naptári dátum fogadható el, datetime nem."""
    if type(value) is not date:
        raise ValueError("Naptári dátum szükséges, időpont nélkül.")


@dataclass(frozen=True)
class PlanningTask:
    """A számításhoz szükséges változtathatatlan feladatadatok.

    A nagyobb pozitív fontosság előrébb sorol azonos határidőnél.
    A tárolt óraszám Decimal; a létrehozás int és float értéket is elfogad.
    """

    task_id: int
    deadline: date
    remaining_hours: Decimal
    importance: int = 1
    is_completed: bool = False

    def __post_init__(self) -> None:
        if type(self.task_id) is not int or self.task_id <= 0:
            raise ValueError("A feladatazonosító pozitív egész szám legyen.")
        if type(self.importance) is not int or self.importance <= 0:
            raise ValueError("A fontosság pozitív egész szám legyen.")
        if type(self.is_completed) is not bool:
            raise ValueError("A készültségi jelző logikai érték legyen.")
        _validate_date(self.deadline)
        object.__setattr__(self, "remaining_hours", _hours(self.remaining_hours))


@dataclass(frozen=True)
class DeadlineLoad:
    """Aznap esedékes munka, összesített szükséglet, kapacitás és hiány."""

    deadline: date
    required_hours: Decimal
    available_hours: Decimal
    shortage_hours: Decimal
    task_hours: Decimal


@dataclass(frozen=True)
class WorkloadAnalysis:
    """Változtathatatlan elemzési eredmény, határidőnkénti összesítéssel."""

    ordered_tasks: tuple[PlanningTask, ...]
    overdue_tasks: tuple[PlanningTask, ...]
    deadlines: tuple[DeadlineLoad, ...]


def order_tasks(tasks: Iterable[PlanningTask]) -> tuple[PlanningTask, ...]:
    """Hagyd ki a kész feladatokat, majd rendezz határidő/fontosság/ID szerint.

    Minden azonosító legyen egyedi, a kész feladatokat is beleértve.
    A bemeneti gyűjteményt nem módosítja.
    """
    items = tuple(tasks)
    if any(not isinstance(task, PlanningTask) for task in items):
        raise ValueError("A lista csak PlanningTask feladatokat tartalmazhat.")
    if len({task.task_id for task in items}) != len(items):
        raise ValueError("A feladatazonosítóknak egyedinek kell lenniük.")
    return tuple(sorted(
        (task for task in items if not task.is_completed),
        key=lambda task: (task.deadline, -task.importance, task.task_id),
    ))


def calculate_available_hours(
    reference_date: date,
    deadline: date,
    daily_capacity_hours: Decimal | int | float,
) -> Decimal:
    """Számíts kapacitást mindkét szélső nap beszámításával.

    Lejárt határidőhöz nulla kapacitás tartozik. Hétvégén is ugyanakkora
    kapacitással számolunk. A napi kapacitás pozitív és véges legyen.
    """
    _validate_date(reference_date)
    _validate_date(deadline)
    capacity = _hours(daily_capacity_hours)
    if capacity == 0:
        raise ValueError("A napi tanulási kapacitásnak pozitívnak kell lennie.")
    days = max(0, (deadline - reference_date).days + 1)
    return capacity * days


def analyze_workload(
    tasks: Iterable[PlanningTask],
    daily_capacity_hours: Decimal | int | float,
    reference_date: date,
) -> WorkloadAnalysis:
    """Összegezd az egyes határidőkig szükséges munkát és a kapacitáshiányt.

    A lejárt, befejezetlen feladatok külön listába kerülnek, a jövőbeli
    terhelésbe nem számítanak bele. A kész feladatok kimaradnak.
    A task_hours az adott nap feladataié, a required_hours a kezdőnaptól
    addig összesített munka. A hiány legalább nulla.
    """
    # Üres feladatlistánál is ellenőrizzük a konfigurációt.
    calculate_available_hours(reference_date, reference_date, daily_capacity_hours)
    pending = order_tasks(tasks)
    ordered = tuple(task for task in pending if task.deadline >= reference_date)
    overdue = tuple(task for task in pending if task.deadline < reference_date)
    required = Decimal(0)
    deadlines = []
    for deadline, group in groupby(ordered, key=lambda task: task.deadline):
        task_hours = sum((task.remaining_hours for task in group), Decimal(0))
        required += task_hours
        available = calculate_available_hours(
            reference_date, deadline, daily_capacity_hours
        )
        deadlines.append(DeadlineLoad(
            deadline=deadline,
            required_hours=required,
            available_hours=available,
            shortage_hours=max(Decimal(0), required - available),
            task_hours=task_hours,
        ))
    return WorkloadAnalysis(
        ordered_tasks=ordered,
        overdue_tasks=overdue,
        deadlines=tuple(deadlines),
    )
