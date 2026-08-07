from django.contrib import admin
from .models import Location, Restaurant,Order,Delivery

# Register your models here.
@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    """
    Admin configuration for Location.
    Allows filtering and searching by city and state to verify
    correct loading of geographical data.
    """
    #show fields as columns, improving readability
    list_display = ("city", "state", "latitude", "longitude")

    #enables search 
    search_fields = ("city", "state")

    #allow quick filtering 
    list_filter = ("state",)

@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    """
    Admin configuration for Restaurant.
    Displays restaurant name and location to confirm correct
    relationship mapping with Location.
    """

    list_display = ("name", "location")
    search_fields = ("name", "location__city", "location__state")
    list_filter = ("location__state",)

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """
    Admin configuration for Order.
    Allows inspection of order timing, cancellation state,
    and customer ratings for analytics verification.
    """

    list_display = (
        "order_id",
        "restaurant",
        "order_time",
        "is_cancelled",
        "customer_rating",
        "is_completed",
    )
    search_fields = ("order_id", "restaurant__name")
    list_filter = ("is_cancelled", "is_completed")

    #sort in descending order 
    ordering = ("-order_time",)

@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    """
    Admin configuration for Delivery.
    Used to verify delivery lifecycle states and delivery duration
    after CSV loading and PATCH updates.
    """

    list_display = (
        "order",
        "status",
        "delivery_duration_min",
        "is_late",
        "delivery_time",
    )
    list_filter = ("status", "is_late")

    #sort in descending order
    ordering = ("-delivery_duration_min",)