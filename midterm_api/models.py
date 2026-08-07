from django.db import models

# Create your models here.
class Location(models.Model):
    """
    Represents a physical location for restaurants(city/state + coordinartres)
    Normalising location avois repeating city/state/lat/long on every order row

    """
    #city where restaurant located
    city = models.CharField(max_length=100)

    #state where restaurant located
    state = models.CharField(max_length=50)

    #latitude & longitude for spatial analysis or mapping
    latitude = models.FloatField(null=True,blank=True)

    longitude = models.FloatField(null=True,blank=True)

    class Meta:
        #ensure each location is only stored only once
        constraints = [
            models.UniqueConstraint(
                fields=["city","state","latitude","longitude"],
                name = "unique_location" 
            )
        ]

        #for faster order search
        indexes = [
            models.Index(fields=["city","state"],name="idx_location_city_state"),
        ]
    
    def __str__(self) -> str:
    # clear representation for debugging
        return f"{self.city}, {self.state}"
    

class Restaurant(models.Model):
    """
    Represents a restaurant operating at a specific location
    A restaurant belongs to 1 Location, and can receive many Orders
    """

    #name of restaurant
    name = models.CharField(max_length=200)

    #foreign key linking restaurant to location
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="restaurants"
    )

    class Meta:
        #prevents duplicate restaurant names within the same location
        constraints = [
            models.UniqueConstraint(
                fields=["name","location"],
                name="unique_restaurant_per_location"
            )
        ]

    def __str__(self):
        #clear display of restaurant name 

        return self.name

class Order(models.Model):
    """
    Represents a single customer order placed at a restaurant
    Stores timing, cancellation state, customer rating, and supports soft deletion for cancellation tracking 
    """

    #unique identifier for order taken from CSV
    order_id = models.CharField(max_length=36,primary_key=True)

    #restaurant where order was placed
    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.PROTECT,
        related_name="orders"
    )

    #time when order was placed 
    order_time = models.DateTimeField()

    #whether order is cancelled for soft deletion
    is_cancelled = models.BooleanField(default=False)

    #reason provided when order is cancelled
    cancel_reason = models.CharField(max_length=255, null=True,blank=True)

    #timestamp when order was cancelled
    cancelled_at =models.DateTimeField(null=True,blank=True)

    #customer rating
    customer_rating = models.FloatField(null=True,blank=True)

    #Indicate whether order has been delivered
    is_completed = models.BooleanField(default=False)

    #faster order search 
    class Meta:
        indexes = [
            models.Index(fields=["order_time"],name="idx_order_order_time")
        ]

    def __str__(self):
        #identify which order for debugging 
        return f"Order {self.order_id}"
    

class Delivery(models.Model):
    """
    Stores delivery-related information for an order 
    1 Order has 1 delivery
    This model also tracks delivery status and lateness
    """

    #allow delivery status values for state transitions
    STATUS_ASSIGNED = "assigned"
    STATUS_PICKED_UP = "picked_up"
    STATUS_DELIVERED = "delivered"

    STATUS_CHOICES = [
        (STATUS_ASSIGNED,"Assigned"),
        (STATUS_PICKED_UP,"Picked Up"),
        (STATUS_DELIVERED,"Delivered"),
    ]

    #ensure one-to-one relationship for order and delivery
    order = models.OneToOneField(
        Order,
        on_delete=models.CASCADE,
        related_name="delivery",
    )

    #timestamp when delivery completed, else null value
    delivery_time = models.DateTimeField(null=True,blank=True)

    #total delivery duration in minutes
    delivery_duration_min = models.PositiveBigIntegerField()

    #current delivery status
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ASSIGNED,
    )

    #flag to indicate if delivery was late
    is_late = models.BooleanField(default=False)

    class Meta:
        verbose_name="Delivery"
        verbose_name_plural = "Deliveries"

    def __str__(self):
        #display delivery information for debugging 
        return f"Delivery for Order:{self.order.order_id}"
    
