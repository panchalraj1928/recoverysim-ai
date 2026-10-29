# Alembic Database Migrations

This directory contains Alembic environment scripts and database migration versions for RecoverySim AI.

## Usage
- Generate a new migration:
  `alembic revision --autogenerate -m "create_initial_tables"`
- Apply all pending migrations:
  `alembic upgrade head`
- Downgrade one revision:
  `alembic downgrade -1`
