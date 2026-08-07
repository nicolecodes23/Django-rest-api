from django.urls import path

from .views import (
    RestaurantAnalyticsView,
    CancellationAnalyticsView,
    PeakHoursAnalyticsView,
    OrderCreateView,
    DeliveryUpdateView,
    OrderSoftDeleteView,
    create_order_form,
    cancel_order_form
)

urlpatterns = [
    path('analytics/restaurants/',RestaurantAnalyticsView.as_view()),
    path('analytics/cancellations/',CancellationAnalyticsView.as_view()),
    path('analytics/peak-hours/',PeakHoursAnalyticsView.as_view()),
    path('orders/',OrderCreateView.as_view()),
    path('deliveries/<int:pk>/',DeliveryUpdateView.as_view()),
    path('orders/<str:order_id>/',OrderSoftDeleteView.as_view()),
    path('create-order/',create_order_form,name="create_order_form"),
    path('cancel-order/',cancel_order_form,name="cancel_order_form"),
]