import logging
import time

from celery import shared_task

from orders.models import Order
from .base import BaseOrderTask


logger = logging.getLogger(__name__)


class OrderProcessingTask(BaseOrderTask):
    """
    
    """
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        super().on_failure(exc, task_id, args, kwargs, einfo)
        order_id = kwargs.get("order_id") or (args[0] if args else None)
        if order_id:
            Order.objects.filter(id=order_id).update(status=Order.Status.FAILED)
            logger.error(
                f"Order {order_id} marked FAILED after exhausted retries"
            )


@shared_task(base=OrderProcessingTask, bind=True)
def process_order_task(self, order_id, simulate_failure=False):
    order = Order.objects.get(id=order_id)

    if order.status == Order.Status.COMPLETED:
        logger.info(
            f"Order {order.id} already completed; skipping duplicate run"
        )

        return {
            "order_id": order.id,
            "customer_email": order.customer_email,
            "total_amount": str(order.total_amount),
            "status": order.status,
            "skipped": True,
            "reason": "Order already completed",
        }

    if order.status == Order.Status.PENDING:
        claimed = Order.objects.filter(
            id=order.id,
            status=Order.Status.PENDING,
        ).update(status=Order.Status.PROCESSING)

        if claimed == 0:
            order.refresh_from_db()
            logger.info(
                "Skipping concurrent duplicate order processing | order_id=%s current_status=%s",
                order.id,
                order.status,
            )
            return {
                "order_id": order.id,
                "status": order.status,
                "skipped": True,
                "reason": "Order already claimed or processed",
            }
        order.status = Order.Status.PROCESSING

    logger.info(
        "Processing order | order_id=%s status=%s attempt=%d/%d",
        order.id,
        order.status,
        self.request.retries + 1,
        self.max_retries + 1,
    )

    # Simulated worker-side processing delay (decoupled from HTTP request)
    time.sleep(5)

    # Simulated transient failure (recovers on 3rd attempt) or exhausted failure ("exhaust")
    if simulate_failure == "exhaust" or (simulate_failure is True and self.request.retries < 2):
        raise ConnectionError(f"Simulated payment gateway timeout for Order {order.id}")

    order.status = Order.Status.COMPLETED
    order.save(update_fields=["status", "updated_at"])

    logger.info(f"Order {order.id} completed; total amount: {order.total_amount}")

    return {
        "order_id": order.id,
        "customer_email": order.customer_email,
        "total_amount": str(order.total_amount),
        "status": order.status,
        "attempts": self.request.retries + 1,
        "skipped": False,
    }

@shared_task(base=BaseOrderTask, bind=True)
def send_order_confirmation_task(self, order_id):
    order = Order.objects.get(id=order_id)

    # Simulate SMTP delay
    time.sleep(2)

    logger.info(
        f"Order confirmation email sent to {order.customer_email} for Order {order.id}"
    )

    return {
        "order_id": order.id,
        "email_sent_to": order.customer_email
    }