"""Meta: facts about the data behind the app rather than the data itself."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from api import paths
from api.database import DatabaseConnection
from db.schema import pipeline_run

router = APIRouter(prefix=f"{paths.API}/meta")


class Freshness(BaseModel):
    last_pipeline_run_finished_at: datetime | None


@router.get("/freshness")
def freshness(connection: DatabaseConnection) -> Freshness:
    """When the pipeline last finished a run: how current everything else is.

    A run that fails never finishes, so this is also the last successful run.
    """
    finished_at = connection.execute(select(func.max(pipeline_run.c.finished_at))).scalar_one()
    return Freshness(last_pipeline_run_finished_at=finished_at)
