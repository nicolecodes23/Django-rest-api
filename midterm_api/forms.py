from django import forms
from django.utils import timezone


class CreateOrderForm(forms.Form):
    # Identifiers 
    order_id = forms.CharField(
        max_length=64,
        help_text="Must be unique. Example: web-order-0001",
    )

    # Restaurant + Location (so serializer can get_or_create)
    restaurant_name = forms.CharField(max_length=255)
    city = forms.CharField(max_length=100)
    state = forms.CharField(max_length=10)
    latitude = forms.FloatField(required=False)
    longitude = forms.FloatField(required=False)

    # Order fields 
    order_time = forms.DateTimeField(
        input_formats=["%Y-%m-%d %H:%M"],
        help_text="Format: YYYY-MM-DD HH:MM (24h). Example: 2025-03-04 12:30",
    )
    customer_rating = forms.FloatField(required=False, min_value=0, max_value=5)

    # Delivery fields
    delivery_time = forms.DateTimeField(
        input_formats=["%Y-%m-%d %H:%M"],
        required=False,
        help_text="Required if NOT cancelled. Same format as order_time.",
    )
    delivery_duration_min = forms.IntegerField(min_value=1)

    # Cancellation fields 
    is_cancelled = forms.BooleanField(required=False)
    cancel_reason = forms.CharField(required=False, max_length=255)

    def clean(self):
        cleaned = super().clean()

        order_time = cleaned.get("order_time")
        delivery_time = cleaned.get("delivery_time")
        duration = cleaned.get("delivery_duration_min")
        is_cancelled = cleaned.get("is_cancelled")
        reason = (cleaned.get("cancel_reason") or "").strip()


        # If cancelled, require cancel_reason
        if is_cancelled and not reason:
            self.add_error("cancel_reason", "Cancel reason is required when is_cancelled is checked.")

        # If NOT cancelled, we expect a delivery_time and it must be >= order_time
        if not is_cancelled:
            if delivery_time is None:
                self.add_error("delivery_time", "Delivery time is required when order is not cancelled.")
            elif order_time and delivery_time < order_time:
                self.add_error("delivery_time", "Delivery time must be after (or equal to) order time.")

        return cleaned

# cancel order forms 
class CancelOrderForm(forms.Form):
    order_id = forms.CharField(
        max_length=64,
        help_text="Enter an existing order_id (e.g. from your dataset or one you created)."
    )

    cancel_reason = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Customer changed mind"})
    )