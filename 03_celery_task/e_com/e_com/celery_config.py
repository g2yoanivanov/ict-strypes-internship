import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'e_com.settings')
app = Celery('e_com')
app.config_from_object('django.conf:settings', namespace='CELERY')

app.conf.update(
    accept_content=['json'],
    task_serializer='json',
    result_serializer='json',

    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    result_expires=86400,

    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_connection_retry_on_startup=True,

    task_default_queue='celery',
    task_routes={
        "orders.tasks.order_tasks.process_order_task": {"queue": "orders"},
        "orders.tasks.order_tasks.send_order_confirmation_task": {"queue": "emails"},
        "orders.tasks.summary_tasks.generate_daily_sales_summary_task": {"queue": "reports"},
    },

    beat_schedule={
        "generate-daily-sales-summary-every-minute": {
            "task": "orders.tasks.summary_tasks.generate_daily_sales_summary_task",
            "schedule": 60.0,  # Runs every 60 seconds for easy verification
            # "schedule": crontab(hour=23, minute=59), == 23:59 UTC
        },
    },
)




app.autodiscover_tasks()