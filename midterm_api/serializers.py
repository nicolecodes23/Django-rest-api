from __future__ import annotations
from typing import Any, Dict
from rest_framework import serializers
from .models import Delivery, Location, Order, Restaurant


class LocationSerializer(serializers.ModelSerializer):
    """Serializes Location objects for API responses."""

    class Meta:
        model = Location
        # only expose relevant fields 
        fields = ["id", "city", "state", "latitude", "longitude"]


class RestaurantSerializer(serializers.ModelSerializer):
    """Serializes Restaurant objects with their Location for API responses."""

    location = LocationSerializer(read_only=True)

    class Meta:
        model = Restaurant
        fields = ["id", "name", "location"]


class DeliverySerializer(serializers.ModelSerializer):
    """Serializes Delivery objects for API responses."""

    class Meta:
        model = Delivery
        fields = [
            "id",
            "order",
            "delivery_time",
            "delivery_duration_min",
            "status",
            "is_late",
        ]
        read_only_fields = ["id", "is_late"]


class OrderSerializer(serializers.ModelSerializer):
    """
    Serializes Order objects for API responses.
    Includes nested Delivery
    """

    restaurant = RestaurantSerializer(read_only=True)
    delivery = DeliverySerializer(read_only=True)

    class Meta:
        model = Order
        fields = [
            "order_id",
            "restaurant",
            "order_time",
            "is_cancelled",
            "cancel_reason",
            "cancelled_at",
            "customer_rating",
            "is_completed",
            "delivery",
        ]

class OrderCreateDeliveryInputSerializer(serializers.Serializer):
    """
    Nested input for creating a Delivery together with an Order.
    """

    delivery_time = serializers.DateTimeField(required=False, allow_null=True)
    delivery_duration_min = serializers.IntegerField(min_value=1)

    def validate(self, attrs: Dict[str, Any]) -> Dict[str, Any]:
        """Cross-field validation for delivery fields."""
        duration = attrs.get("delivery_duration_min")
        if duration is None or duration <= 0:
            raise serializers.ValidationError(
                {"delivery_duration_min": "delivery_duration_min must be > 0."}
            )
        return attrs


class OrderCreateSerializer(serializers.Serializer):
    """
    Validates input for POST /api/orders.

    Creates:
    - Location (get or create)
    - Restaurant (get or create)
    - Order
    - Delivery (linked to Order)
    """

    order_id = serializers.CharField(max_length=64)
    order_time = serializers.DateTimeField()

    city = serializers.CharField(max_length=100)
    state = serializers.CharField(max_length=50)
    latitude = serializers.FloatField(required=False, allow_null=True)
    longitude = serializers.FloatField(required=False, allow_null=True)

    restaurant = serializers.CharField(max_length=200)

    is_cancelled = serializers.BooleanField(required=False, default=False)
    cancel_reason = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=255
    )
    customer_rating = serializers.FloatField(required=False, allow_null=True)

    delivery = OrderCreateDeliveryInputSerializer()

    def validate(self, attrs: Dict[str, Any]) -> Dict[str, Any]:
        """
        Cross-field validation:
        - If is_cancelled True, cancel_reason required
        - delivery_time must be >= order_time if provided
        - If is_cancelled True, do not allow already delivered in payload
        """
        is_cancelled = attrs.get("is_cancelled", False)
        cancel_reason = (attrs.get("cancel_reason") or "").strip()
        order_time = attrs.get("order_time")
        delivery_payload = attrs.get("delivery", {})
        delivery_time = delivery_payload.get("delivery_time")

        if is_cancelled and not cancel_reason:
            raise serializers.ValidationError(
                {"cancel_reason": "cancel_reason is required when is_cancelled=True."}
            )

        if delivery_time is not None and order_time is not None:
            if delivery_time < order_time:
                raise serializers.ValidationError(
                    {"delivery_time": "delivery_time must be >= order_time."}
                )

        # If cancelled, it should not be delivered already.
        if is_cancelled and delivery_time is not None:
            raise serializers.ValidationError(
                {"delivery_time": "Cancelled orders cannot have a delivery_time set."}
            )

        return attrs

    def create(self, validated_data: Dict[str, Any]) -> Order:
        """
        Create and return Order using validated input.
        """
        delivery_data = validated_data.pop("delivery")

        city = validated_data.pop("city").strip()
        state = validated_data.pop("state").strip()
        lat = validated_data.pop("latitude", None)
        lon = validated_data.pop("longitude", None)

        restaurant_name = validated_data.pop("restaurant").strip()
        order_id = validated_data["order_id"]

        location, _ = Location.objects.get_or_create(
            city=city, state=state, latitude=lat, longitude=lon
        )
        restaurant, _ = Restaurant.objects.get_or_create(
            name=restaurant_name, location=location
        )

        is_cancelled = validated_data.get("is_cancelled", False)
        cancel_reason = (validated_data.get("cancel_reason") or "").strip() or None
        cancelled_at = validated_data["order_time"] if is_cancelled else None

        order = Order.objects.create(
            order_id=order_id,
            restaurant=restaurant,
            order_time=validated_data["order_time"],
            is_cancelled=is_cancelled,
            cancel_reason=cancel_reason,
            cancelled_at=cancelled_at,
            customer_rating=validated_data.get("customer_rating"),
            is_completed=False,
        )

        duration = delivery_data["delivery_duration_min"]
        delivery_time = delivery_data.get("delivery_time")

        # Status + lateness rule aligned with PATCH definition.
        status = Delivery.STATUS_ASSIGNED
        is_late = duration > 45

        Delivery.objects.create(
            order=order,
            delivery_time=delivery_time,
            delivery_duration_min=duration,
            status=status,
            is_late=is_late,
        )

        return order
#Serializer for PATCH, enforces proper status transitions 
class DeliveryPatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Delivery
        fields = ["status", "delivery_time", "delivery_duration_min"]

    # validation for PATCH where delivered must require delivery time; status transtitions must be from assigned -> picked up -> delivered 
    def validate(self, attrs):
        instance = self.instance
        if instance is None:
            raise serializers.ValidationError("DeliveryPatchSerializer requires an instance.")

        # use new values if provided, else fallback to existing instance values 
        new_status = attrs.get("status", instance.status)
        new_delivery_time = attrs.get("delivery_time", instance.delivery_time)

        # allowed transitions
        allowed = {
            Delivery.STATUS_ASSIGNED: {Delivery.STATUS_ASSIGNED, Delivery.STATUS_PICKED_UP},
            Delivery.STATUS_PICKED_UP: {Delivery.STATUS_PICKED_UP, Delivery.STATUS_DELIVERED},
            Delivery.STATUS_DELIVERED: {Delivery.STATUS_DELIVERED},
        }

        # reject invalid transitions 
        if new_status not in allowed.get(instance.status, {instance.status}):
            raise serializers.ValidationError(
                {"status": f"Invalid transition: {instance.status} -> {new_status}"}
            )

        # delivery requries delivery time 
        if new_status == Delivery.STATUS_DELIVERED and new_delivery_time is None:
            raise serializers.ValidationError({"delivery_time": "Required when status=delivered."})

        return attrs

    # apply partial updates and recompute derived fields
    def update(self, instance, validated_data):
        for k, v in validated_data.items():
            setattr(instance, k, v)

        # recompute is_late rule
        instance.is_late = instance.delivery_duration_min > 45
        instance.save()
        return instance


