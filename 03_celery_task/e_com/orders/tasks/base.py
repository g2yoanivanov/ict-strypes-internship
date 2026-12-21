import logging

from celery import Task
from django.db import OperationalError


logger = logging.getLogger(__name__)


class BaseOrderTask(Task):
    """
    
    """
    ack_late = True
    autoretry_for = (ConnectionError, TimeoutError, OperationalError)
    retry_backoff = True
    retry_backoff_max = 60
    retry_jitter = True
    max_retries = 5

    def before_start(self, task_id, args, kwargs):
        logger.info(
            f"Starting task {self.name} with ID {task_id} and args {args}, kwargs {kwargs}"
        )

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        logger.warning(
            f"Retrying task {self.name} with ID {task_id} due to exception: {exc}. Retry count: {self.request.retries}"
        )

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        logger.error(
            f"Task {self.name} with ID {task_id} failed due to exception: {exc}. Traceback: {einfo}"
        )

    def on_success(self, retval, task_id, args, kwargs):
        logger.info(
            f"Task {self.name} with ID {task_id} completed successfully with return value: {retval}"
        )