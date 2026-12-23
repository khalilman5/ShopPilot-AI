"""Accounts of the ShopPilot API (MVP): password hashing, users and sessions.

Stored in a separate SQLite database (data/auth.db), never in data/shoppilot.db.
Each user's shop data will live in its own database (data/users/<user_id>.db).
"""
