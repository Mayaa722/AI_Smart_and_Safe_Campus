"""Borderline mark on violence incidents. Before, it was worked out from the score alone.

Revision ID: 0007_violence_borderline
Revises: 0006_wellbeing
Create Date: 2026-12-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0007_violence_borderline"
down_revision = "0006_wellbeing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incident", sa.Column("borderline", sa.Boolean(), server_default="false", nullable=False),
                  schema="safety")
    # Old incidents keep the mark they had with the old model: below its threshold of 0.49306.
    op.execute("UPDATE safety.incident SET borderline = true "
               "WHERE event_type = 'VIOLENCE' AND confidence_score < 0.49306")


def downgrade() -> None:
    op.drop_column("incident", "borderline", schema="safety")
