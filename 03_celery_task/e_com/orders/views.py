import json
from decimal import Decimal, InvalidOperation

from celery.result import AsyncResult
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from e_com.celery_config import app as celery_app
from .models import Order, SalesSummary

from .tasks.order_tasks import (
    process_order_task,
    send_order_confirmation_task,
)
from .tasks.summary_tasks import generate_daily_sales_summary_task

STATUS_MAP = {
    "PENDING": "pending",
    "RECEIVED": "pending",
    "STARTED": "running",
    "RETRY": "running",
    "SUCCESS": "completed",
    "FAILURE": "failed",
    "REVOKED": "failed",
}


@csrf_exempt
@require_POST
def create_order(request):
    try:
        payload = json.loads(request.body) if request.body else {}
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body."}, status=400)

    customer_email = (payload.get("customer_email") or "").strip()
    raw_amount = payload.get("total_amount")
    simulate_failure = bool(payload.get("simulate_failure", False))

    if not customer_email or raw_amount is None:
        return JsonResponse(
            {"error": "customer_email and total_amount are required."},
            status=400,
        )

    try:
        total_amount = Decimal(str(raw_amount))
        if total_amount <= 0:
            raise InvalidOperation
    except InvalidOperation:
        return JsonResponse(
            {"error": "total_amount must be a positive number."},
            status=400,
        )

    enqueued_tasks = {}

    with transaction.atomic():
        order = Order.objects.create(
            customer_email=customer_email,
            total_amount=total_amount,
        )

        def dispatch_tasks():
            proc_task = process_order_task.delay(
                order.id,
                simulate_failure=simulate_failure,
            )
            email_task = send_order_confirmation_task.delay(order.id)
            enqueued_tasks["process_order_task_id"] = proc_task.id
            enqueued_tasks["confirmation_email_task_id"] = email_task.id

        # Queue tasks only after the Order row commits to the database
        transaction.on_commit(dispatch_tasks)

    return JsonResponse(
        {
            "order_id": order.id,
            "status": order.status,
            "tasks": enqueued_tasks,
        },
        status=201,
    )


@require_GET
def order_detail(request, order_id: int):
    order = get_object_or_404(Order, pk=order_id)
    return JsonResponse(
        {
            "order_id": order.id,
            "customer_email": order.customer_email,
            "total_amount": str(order.total_amount),
            "status": order.status,
            "created_at": order.created_at.isoformat(),
            "updated_at": order.updated_at.isoformat(),
        }
    )


@require_GET
def task_status(request, task_id: str):
    result = AsyncResult(task_id, app=celery_app)
    celery_state = result.state

    data = {
        "task_id": task_id,
        "status": STATUS_MAP.get(celery_state, "pending"),
        "celery_state": celery_state,
    }

    if result.successful():
        data["result"] = result.result
    elif result.failed():
        data["error"] = str(result.result)
    elif celery_state == "RETRY" and result.info:
        data["detail"] = f"Retrying after error: {result.info}"

    return JsonResponse(data)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def sales_summary(request):
    if request.method == "POST":
        try:
            payload = json.loads(request.body) if request.body else {}
        except json.JSONDecodeError:
            return JsonResponse({"error": "Invalid JSON body."}, status=400)

        target_date = payload.get("date")
        task = generate_daily_sales_summary_task.delay(target_date)
        return JsonResponse(
            {
                "message": "Daily sales summary generation queued.",
                "task_id": task.id,
            },
            status=202,
        )

    summaries = [
        {
            "date": item.date.isoformat(),
            "total_orders": item.total_orders,
            "total_revenue": str(item.total_revenue),
            "updated_at": item.updated_at.isoformat(),
        }
        for item in SalesSummary.objects.all()[:30]
    ]
    return JsonResponse({"summaries": summaries})
