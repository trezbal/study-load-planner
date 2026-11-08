"""A tantárgynév ellenőrzése adatbázis nélkül."""

import pytest
from pydantic import ValidationError

from backend.schemas.subject import SubjectCreate, SubjectUpdate


@pytest.mark.parametrize("schema", [SubjectCreate, SubjectUpdate])
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Programozás", "Programozás"),
        (" \tProgramozás\n ", "Programozás"),
        ("Adatbázisok és SQL", "Adatbázisok és SQL"),
        ("A", "A"),
        ("a" * 200, "a" * 200),
        ("  " + "a" * 200 + "  ", "a" * 200),
    ],
)
def test_name_is_trimmed_before_length_validation(schema, name, expected):
    assert schema(name=name).name == expected


@pytest.mark.parametrize("schema", [SubjectCreate, SubjectUpdate])
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": ""},
        {"name": " \t\n "},
        {"name": "a" * 201},
        {"name": " " + "a" * 201 + " "},
        {"name": None},
        {"name": 123},
        {"name": True},
        {"name": []},
    ],
)
def test_invalid_name_raises_validation_error(schema, payload):
    with pytest.raises(ValidationError) as error:
        schema(**payload)
    assert error.value.errors()[0]["loc"] == ("name",)
