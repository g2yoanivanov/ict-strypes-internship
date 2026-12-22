from django.urls import path

from . import views

urlpatterns = [
    path("orders/", views.create_order, name="create-order"),
    path("orders/<int:order_id>/", views.order_detail, name="order-detail"),
    path("tasks/<str:task_id>/", views.task_status, name="task-status"),
    path("sales-summary/", views.SalesSummaryView.as_view(), name="sales-summary"),
]
