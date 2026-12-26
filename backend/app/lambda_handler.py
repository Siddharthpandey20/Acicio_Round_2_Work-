"""AWS Lambda entry points: the web app behind a function URL, and the scheduled worker."""

from mangum import Mangum

from . import worker
from .main import app

web = Mangum(app, lifespan="off")


def scheduled(event, context):
    return worker.tick(budget_s=max(10, context.get_remaining_time_in_millis() / 1000 - 60))
