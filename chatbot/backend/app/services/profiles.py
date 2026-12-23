from decimal import Decimal
from pathlib import Path
from sqlite3 import Row
from uuid import UUID, uuid4

from ..database.sqlite import connection
from ..schemas.business import BusinessProfile, ProfileInput


def _parameters(profile_id: UUID, profile: ProfileInput) -> dict:
    # Keep amounts exact in SQLite, including values like 19.99.
    return {
        **profile.model_dump(exclude={"marketing_budget"}),
        "budget_minor": int(profile.marketing_budget * 100),
        "id": str(profile_id),
    }


def _profile(row: Row) -> BusinessProfile:
    fields = dict(row)
    fields["marketing_budget"] = Decimal(fields.pop("budget_minor")) / 100
    return BusinessProfile.model_validate(fields)


class ProfileService:
    def __init__(self, path: Path):
        self.path = path

    def create(self, profile: ProfileInput) -> BusinessProfile:
        with connection(self.path) as db:
            row = db.execute(
                """
                INSERT INTO business_profiles (
                    id, business_name, industry, location, target_audience,
                    marketing_objective, budget_minor, currency, preferred_language, description
                ) VALUES (
                    :id, :business_name, :industry, :location, :target_audience,
                    :marketing_objective, :budget_minor, :currency, :preferred_language, :description
                ) RETURNING *
                """,
                _parameters(uuid4(), profile),
            ).fetchone()
            return _profile(row)

    def get(self, profile_id: UUID) -> BusinessProfile | None:
        with connection(self.path) as db:
            row = db.execute(
                "SELECT * FROM business_profiles WHERE id = ?", (str(profile_id),)
            ).fetchone()
            return _profile(row) if row else None

    def update(self, profile_id: UUID, profile: ProfileInput) -> BusinessProfile | None:
        with connection(self.path) as db:
            row = db.execute(
                """
                UPDATE business_profiles SET
                    business_name = :business_name, industry = :industry, location = :location,
                    target_audience = :target_audience, marketing_objective = :marketing_objective,
                    budget_minor = :budget_minor, currency = :currency,
                    preferred_language = :preferred_language, description = :description
                WHERE id = :id RETURNING *
                """,
                _parameters(profile_id, profile),
            ).fetchone()
            return _profile(row) if row else None
