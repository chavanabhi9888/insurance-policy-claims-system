import os

from celery import Celery
from celery.signals import before_task_publish, task_postrun, task_prerun

from apps.common.context import get_request_id, set_request_id

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("insurance")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@before_task_publish.connect
def _propagate_request_id(headers=None, **_):
    """Carry the HTTP request id into task logs."""
    if headers is not None:
        headers["request_id"] = get_request_id()


@task_prerun.connect
def _bind_request_id(task=None, **_):
    set_request_id(getattr(task.request, "request_id", None) or task.request.id or "-")


@task_postrun.connect
def _clear_request_id(**_):
    set_request_id("-")
