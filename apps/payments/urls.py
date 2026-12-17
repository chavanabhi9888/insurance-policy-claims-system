from django.urls import path

from . import views

urlpatterns = [
    path("payments", views.PaymentListView.as_view(), name="payments"),
    path("payments/webhook/razorpay", views.RazorpayWebhookView.as_view(), name="razorpay-webhook"),
    path("payments/<int:pk>", views.PaymentDetailView.as_view(), name="payment-detail"),
    path("payments/<int:pk>/simulate-capture", views.SimulateCaptureView.as_view(), name="simulate-capture"),
    path("refunds", views.RefundListView.as_view(), name="refunds"),
]
