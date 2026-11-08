"""A tantárgy létrehozásához szükséges bemenet ellenőrzése."""

from pydantic import BaseModel, ConfigDict, Field


class SubjectCreate(BaseModel):
    """Tantárgynév: szélső szóközök nélkül, 1–200 karakterrel."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)


class SubjectUpdate(SubjectCreate):
    """Átnevezés: ugyanazok a névszabályok, mint létrehozáskor.

    Jelenleg csak a név módosítható, ezért azt kötelező megadni.
    """


class SubjectRead(BaseModel):
    """Egy tantárgy API-válasza, ORM-objektumból is előállítható."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
