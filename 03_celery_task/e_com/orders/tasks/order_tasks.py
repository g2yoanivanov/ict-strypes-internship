import logging
import time

from celery import shared_task

from orders.models import Order
from .base import BaseOrderTask


logger = logging.getLogger(__name__)


class OrderProccessingTask(BaseOrderTask):
    """
    
    """
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        super().on_failure(exc, task_id, args, kwargs, einfo)
        order_id = kwargs.get("order_id") or (args[0] if args else None)
        if order_id:
            Order.objects.filter(id=order_id).update(status=Order.Status.FAILED)


@shared_task(base=OrderProccessingTask, bind=True)
def process_order_task(self, order_id, simulate_failure=False):
    order = Order.objects.get(id=order_id)

    if order.status == Order.Status.COMPLETED:
        logger.info(
            f"Order {order.id} already completed; skipping duplicate run"
        )

    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status", "updated_at"])

    # Simulating payment capture and inventory allocation
    time.sleep(5)

    # Simulating failure
    if simulate_failure and self.request.retries < 2:
        raise ConnectionError(
            f"Simulated payment failed for Order {order.id}"
        )

    order.status = Order.Status.COMPLETED
    order.save(update_fields=["status", "updated_at"])

    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": str(order.total_amount)
    }

@shared_task(base=BaseOrderTask, bind=True)
def send_order_confirmation_task(self, order_id):
    order = Order.objects.get(order_id)

    # Simulate SMTP delay
    time.sleep(2)

    logger.info(
        f"Order confirmation email sent to {order.customer_email} for Order {order.id}"
    )

    return {
        "order_id": order.id,
        "email_sent_to": order.customer_email
    }