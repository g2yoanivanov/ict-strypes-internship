import logging
from datetime import date
from decimal import Decimal

from celery import shared_task
from django.db.models import (
    Count,
    Sum
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from orders.models import (
    Order,
    SalesSummary
)
from .base import BaseOrderTask


logger = logging.getLogger(__name__)


@shared_task(base=BaseOrderTask, bind=True)
def generate_daily_sales_summary_task(self, target_date_str = None):
    target_date = (
        date.fromisoformat(target_date_str)
        if target_date_str
        else timezone.localdate() 
    )

    metrics = Order.objects.filter(
        created_at__date=target_date,
        status=Order.Status.COMPLETED
    ).aggregate(
        total_orders=Count("id"),
        total_revenue=Coalesce(Sum("total_amount"), Decimal("0.00"))
    )

    summary, _ = SalesSummary.objects.update_or_create(
        date=target_date,
        defaults={
            "total_orders": metrics["total_orders"],
            "total_revenue": metrics["total_revenue"]
        }
    )

    logger.info(
        f"Daily summary for {summary.date} updated: Orders: {summary.total_orders}, Revenue: {summary.total_revenue}"
    )

    return {
        "date": summary.date.isoformat(),
        "total_orders": summary.total_orders,
        "total_revenue": str(summary.total_revenue)
    }
    