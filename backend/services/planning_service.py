"""Az adatbázisból betöltött feladatok és a tiszta számítás összekötése."""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from backend.services.planning import PlanningTask, WorkloadAnalysis, analyze_workload
from backend.services.task import list_tasks


class PlanningService:
    """Készíts terheléselemzést a tárolt feladatokból, az adatok módosítása nélkül."""

    def __init__(self, session: Session) -> None:
        """A munkamenetet a hívó adja át és zárja le."""
        self.session = session

    def analyze(
        self,
        daily_capacity_hours: Decimal,
        reference_date: date,
    ) -> WorkloadAnalysis:
        """Töltsd be a feladatokat, készíts számítási bemenetet, és elemezd őket."""
        tasks = list_tasks(self.session)

        planning_tasks = [
            PlanningTask(
                task_id=task.id,
                deadline=task.deadline,
                remaining_hours=task.remaining_hours,
                importance=task.importance,
                is_completed=task.is_completed,
            )
            for task in tasks
        ]

        return analyze_workload(
            tasks=planning_tasks,
            daily_capacity_hours=daily_capacity_hours,
            reference_date=reference_date,
        )
