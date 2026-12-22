"""Read-only access to the business data entered through Part 1 (onboarding).

Nothing in this package writes to, creates or migrates a database.
"""

from .snapshot import BusinessSnapshot, read_business_snapshot

__all__ = ["BusinessSnapshot", "read_business_snapshot"]
