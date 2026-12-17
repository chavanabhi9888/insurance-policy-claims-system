from django.urls import path

from . import views

urlpatterns = [
    path("products", views.ProductListView.as_view(), name="products"),
    path("products/<slug:code>", views.ProductDetailView.as_view(), name="product-detail"),
    path("rate-tables", views.RateTableListCreateView.as_view(), name="rate-tables"),
    path("rate-tables/<int:pk>", views.RateTableDetailView.as_view(), name="rate-table-detail"),
]
