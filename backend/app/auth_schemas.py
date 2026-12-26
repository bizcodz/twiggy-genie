from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Input):
    city: Literal[
        "Bengaluru",
        "Chennai",
        "Delhi",
        "Hyderabad",
        "Mumbai",
        "Pune"
    ]

    diet: Literal[
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    allergens: list[Literal[
        "dairy",
        "egg",
        "gluten",
        "peanut",
        "shellfish",
        "soy",
        "tree_nut"
    ]]

    budget: int = Field(
        default=500,
        strict=True,
        ge=0,
        le=21_474_836
    )

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(cls, value):
        return (
            value.strip().title()
            if isinstance(value, str)
            else value
        )

    @field_validator("allergens", mode="before")
    @classmethod
    def normalize_allergens(cls, values):
        if not isinstance(values, list) or not all(
            isinstance(v, str) for v in values
        ):
            raise ValueError("Expected a list of allergens")

        aliases: dict[str, str] = {
            "peanuts": "peanut",
            "milk": "dairy",
            "tree_nuts": "tree_nut"
        }

        names = [
            v.strip().lower().replace(" ", "_")
            for v in values
        ]

        return sorted({
            aliases[v] if v in aliases else v
            for v in names
        })

class Login(Input):
    email: EmailStr

    password: SecretStr = Field(
        min_length=1,
        max_length=128
    )


class DeliveryProfile(Profile):
    address: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=300
        )
    ]

    lat: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        strict=True
    )

    lng: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        strict=True
    )

    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Provide both coordinates or neither"
            )

        return self


class Signup(DeliveryProfile, Login):
    password: SecretStr = Field(
        min_length=15,
        max_length=128
    )


class TokenOut(BaseModel):
    token: str


class Me(Profile):
    id: UUID
    kind: Literal["registered", "eval"]
    email: str | None
    address: str | None
    lat: float | None
    lng: float | None