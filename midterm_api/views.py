from __future__ import annotations
import sys
import json
from typing import Any
from django.db.models import Avg,Count,F,IntegerField,Case,When
from django.db.models.functions import ExtractHour
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.shortcuts import render
import django
import rest_framework
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Delivery,Order
from .serializers import DeliveryPatchSerializer,OrderCreateSerializer, OrderSerializer
from .forms import CreateOrderForm, CancelOrderForm

# Main landing page: shows endpoint hyperlinks + version + admin credentials
def home(request):
    endpoints = [
        {
            # Endpoint 1
            "name": "Restaurant Performance Analytics",
            "method": "GET",
            "url": "/api/analytics/restaurants/",
            "desc": "This endpoint analyses restaurant performance based on orders and deliveries, with filters.",
            "example_url": "/api/analytics/restaurants/?start=2025-03-01&end=2025-03-31&city=Los%20Angeles&min_rating=4&min_duration=20&max_duration=60&is_cancelled=false",
            "note": "Use query parameters to filter results (start/end/city/state/min_rating/min_duration/max_duration/is_cancelled).",
        },
        {   # Endpoint 2
            "name": "Cancellation Analytics",
            "method": "GET",
            "url": "/api/analytics/cancellations/",
            "desc": "This endpoints analyses why, where and how often orders are cancelled.",
            "example_url": "/api/analytics/cancellations/?city=Los%20Angeles&state=CA&start=2025-02-01&end=2025-03-31",
            "note": "Useful for understanding why cancellations happen (groups by cancel_reason).",
        },
        {   # Endpoint 3
            "name": "Peak Hours Analytics",
            "method": "GET",
            "url": "/api/analytics/peak-hours/",
            "desc": "This endpoint shows when orders are busiest by the hour of the day.",
            "example_url": "/api/analytics/peak-hours/?city=Los%20Angeles&start=2025-03-01&end=2025-03-31",
            "note": "Time-based endpoint (hourly trends).",
        },
        {
            # Endpoint 4
            "name": "Create Order",
            "method": "POST",
            "url": "/api/create-order/",
            "desc": "This endpoint allows creating a new order together with its delivery details.",
            "example_url": None,
            "note": "Open the form, submit, then copy PATCH link shown after successful form submission.",
        },
        {   
            # Endpoint 5
            "name": "Update Delivery Status",
            "method": "PATCH",
            "url": "/api/deliveries/<int:pk>/",
            "desc": "This endpoint updates delivery progress of an order. Enforces status transitions and requires delivery_time when status becomes delivered.",
            "example_url": None,
            "note": "Test using DRF browsable API: open a real delivery id (you can get from POST) then PATCH with JSON.",
        },
        {   # Endpoint 6
            "name": "Cancel order (soft delete)",
            "method": "DELETE",
            "url": "/api/cancel-order/",
            "desc": "This endpoint cancels an order without removing it from the database. Blocks cancellation if delivery is already delivered (returns 409).",
            "example_url": None,
            "note": "Test using form: enter then DELETE.",
        },
        {
            # Djano Admin 
            "name": "Admin site",
            "method": "GET",
            "url": "/admin/",
            "desc": "Django Admin interface for managing database records.",
            "example_url": None,
            "note": "Login using the credentials shown on the right.",
        },
    ]

    # Runtime versions for examiner reproducibility 
    context = {
        "endpoints": endpoints,
        "python_version": sys.version.split()[0],
        "django_version": django.get_version(),
        "drf_version": rest_framework.VERSION,
        "admin_username": "student",
        "admin_password": "123",
        "packages_used": [
            f"Django=={django.get_version()}",
            f"djangorestframework=={rest_framework.VERSION}",
        ],
    }

    return render(request, "midterm_api/home.html", context)



# Create your views here.
# 1) For GET /api/analytics/restaurants
class RestaurantAnalyticsView(APIView):
    """
    Returns per-restaurant analytics with filtering and aggregation.

    This endpoint demonstrates:
    - joins across Restaurant -> Order -> Delivery -> Location
    - filtering by date, region, rating, duration, cancellation
    """

    def get(self, request):
        # Start from Order table and join models to avoid extra queries
        qs = (
            Order.objects
            .select_related("restaurant", "restaurant__location", "delivery")
        )

        # Read optional query parameters (all are strings from URL)
        start = request.GET.get("start")
        end = request.GET.get("end")
        city = request.GET.get("city")
        state = request.GET.get("state")
        is_cancelled = request.GET.get("is_cancelled")
        min_rating = request.GET.get("min_rating")
        min_duration = request.GET.get("min_duration")
        max_duration = request.GET.get("max_duration")

        # Apply filters only if user provided the parameter 
        if start:
            qs = qs.filter(order_time__gte=start)
        if end:
            qs = qs.filter(order_time__lte=end)
        if city:
            qs = qs.filter(restaurant__location__city__iexact=city)
        if state:
            qs = qs.filter(restaurant__location__state__iexact=state)
        # Convert true or false string into boolean before filtering
        if is_cancelled is not None:
            qs = qs.filter(is_cancelled=is_cancelled.lower() == "true")
        if min_rating:
            qs = qs.filter(customer_rating__gte=min_rating)
        if min_duration:
            qs = qs.filter(delivery__delivery_duration_min__gte=min_duration)
        if max_duration:
            qs = qs.filter(delivery__delivery_duration_min__lte=max_duration)

        # Aggregations 
        # Group by restaurants and comput metrics for each restaurant
        data = (
            qs.values(
                restaurant_pk=F("restaurant__id"),
                restaurant_name=F("restaurant__name"),
            )
            .annotate(
                order_count=Count("order_id"), # how many orders per restaurant 
                avg_delivery_duration=Avg("delivery__delivery_duration_min"),
                avg_customer_rating=Avg("customer_rating"),
                # calculate average across orders 
                cancel_rate=Avg(
                    Case(
                        When(is_cancelled = True, then=1),
                        default=0,
                        output_field = IntegerField(),
                    )
                ),

            )
            # show highest order count restaurant first 
            .order_by("-order_count")
        )

        # DRF response will serialize the values to JSON
        return Response(data)


# 2) For GET /api/analytics/cancellations
class CancellationAnalyticsView(APIView):
    """
    Focuses on cancellation behaviour and reasons.

    Demonstrates:
    - grouping by cancel_reason
    - rate calculations
    - comparison between cancelled vs non-cancelled deliveries
    """

    # Base query with joins 
    def get(self, request):
        qs = (
            Order.objects
            .select_related("restaurant", "restaurant__location", "delivery")
        )

        # Filters from query parameter 
        city = request.GET.get("city")
        state = request.GET.get("state")
        start = request.GET.get("start")
        end = request.GET.get("end")
        min_duration = request.GET.get("min_duration")
        max_duration = request.GET.get("max_duration")
        restaurant = request.GET.get("restaurant")

        # Apply filter if provided by user 
        if city:
            qs = qs.filter(restaurant__location__city__iexact=city)
        if state:
            qs = qs.filter(restaurant__location__state__iexact=state)
        if start:
            qs = qs.filter(order_time__gte=start)
        if end:
            qs = qs.filter(order_time__lte=end)
        if min_duration:
            qs = qs.filter(delivery__delivery_duration_min__gte=min_duration)
        if max_duration:
            qs = qs.filter(delivery__delivery_duration_min__lte=max_duration)
        if restaurant:
            qs = qs.filter(restaurant__name__iexact=restaurant)

        # Total orders after filtering, later used to compute cancellation rate
        total_orders = qs.count()
        cancelled_qs = qs.filter(is_cancelled=True)

        # Group cancelled orders by cancel reason and count each reason 
        by_reason = (
            cancelled_qs.values("cancel_reason")
            .annotate(count=Count("order_id"))
            .order_by("-count")
        )

        # Avg delivery duration for cancelled orderes , may be none
        avg_cancelled = cancelled_qs.aggregate(
            avg_duration=Avg("delivery__delivery_duration_min")
        )

        # Avg delivery duration for fulfilled orders 
        avg_not_cancelled = qs.filter(is_cancelled=False).aggregate(
            avg_duration=Avg("delivery__delivery_duration_min")
        )

        # Return JSON object 
        return Response({
            "total_orders": total_orders,
            "cancellation_count": cancelled_qs.count(),
            "cancellation_rate": (
                cancelled_qs.count() / total_orders if total_orders else 0
            ),
            "top_cancel_reasons": list(by_reason),
            "avg_duration_cancelled": avg_cancelled["avg_duration"],
            "avg_duration_not_cancelled": avg_not_cancelled["avg_duration"],
        })

# 3) For GET /api/analytics/peak-hours
class PeakHoursAnalyticsView(APIView):
    """
    Time-based analytics endpoint.
    Groups orders by hour(order_time) and computes key metrics.
    """

    def get(self, request):
        # Base query with joins 
        qs = (
            Order.objects
            .select_related("restaurant__location", "delivery")
        )

        # filters 
        city = request.GET.get("city")
        state = request.GET.get("state")
        start = request.GET.get("start")
        end = request.GET.get("end")

        if city:
            qs = qs.filter(restaurant__location__city__iexact=city)
        if state:
            qs = qs.filter(restaurant__location__state__iexact=state)
        if start:
            qs = qs.filter(order_time__gte=start)
        if end:
            qs = qs.filter(order_time__lte=end)

        # Extract hour from order time, then group by hour and compute metrics per hour 
        data = (
            qs.annotate(hour=ExtractHour("order_time"))
            .values("hour")
            .annotate(
                order_count=Count("order_id"),
                avg_delivery_duration=Avg("delivery__delivery_duration_min"),
                cancel_rate=Avg(
                    Case(
                        When(is_cancelled=True, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                ),
                avg_rating=Avg("customer_rating"),
            )
            # sort chronologically 
            .order_by("hour")
        )

        return Response(data)

# 4) For POST /api/orders
class OrderCreateView(APIView):
    """
    POST /api/orders/
    Creates Location + Restaurant (get_or_create), then Order, then Delivery linked to Order.
    """

    def post(self, request):
        # Validate incoming JSON payload 
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Save runs serializer create and writes to database 
        order = serializer.save()
        # Return the newly created order in response body 
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

# 5) For PATCH /api/deliveries/{id}
class DeliveryUpdateView(APIView):
    """
    PATCH /api/deliveries/{id}/
    Updates delivery status; serializer enforces transitions and required fields 
    """

    def patch(self, request, pk: int):
        # Fetch delivery, if pk does not exist, then will raise DoesNotExist 
        delivery = Delivery.objects.select_related("order").get(pk=pk)

        # Validate patch body
        serializer = DeliveryPatchSerializer(instance=delivery, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            {
                "message": "Delivery updated",
                "id": delivery.pk,
                "order_id": delivery.order.order_id,
                "status": delivery.status,
                "delivery_time": delivery.delivery_time,
                "delivery_duration_min": delivery.delivery_duration_min,
                "is_late": delivery.is_late,
            },
            status=status.HTTP_200_OK,
        )
    
# 6) For  DELETE /api/orders/{id}
class OrderSoftDeleteView(APIView):
    """
    DELETE /api/orders/{order_id}/
    Soft-cancels an order unless its delivery is already delivered.
    """

    def delete(self, request, order_id: str):
        # Fetch order and join related delivery to check status 
        order = Order.objects.select_related("restaurant").select_related("delivery").get(order_id=order_id)

        # Reverse 1 to 1 access 
        try:
            delivery = getattr(order,"delivery")
        except Delivery.DoesNotExist:
            delivery = None

        # Block cancellation if delivered (business rule)
        if delivery is not None and delivery.status == Delivery.STATUS_DELIVERED:
            return Response(
                {"detail": "Cannot cancel an order that is already delivered."},
                status=status.HTTP_409_CONFLICT,
            )

        # Get cancel reason from request JSON body
        reason = request.data.get("cancel_reason") if isinstance(request.data, dict) else None
        # Default reason if form not filled 
        if not reason or str(reason).strip() == "":
            reason = "Cancelled by user"

        # mark cancelled fields instead of deleting row 
        order.is_cancelled = True
        order.cancel_reason = reason
        order.cancelled_at = timezone.now()
        order.is_completed = False
        order.save()

        # keep delivery status consistent
        if delivery is not None:
            delivery.status = Delivery.STATUS_ASSIGNED
            delivery.delivery_time = None
            delivery.save()

        return Response(
            {"message": "Order cancelled (soft delete)", "order_id": order.order_id, "cancel_reason": reason},
            status=status.HTTP_200_OK,
        )

def _attach_serializer_errors_to_form(form, errors):
    """
    Converts DRF serializer errors (possibly nested) into Django form errors.
    Allowing HTML form to display DRF serializer validation issues nicely 
    """
    if not isinstance(errors, dict):
        form.add_error(None, str(errors))
        return

    for field, messages in errors.items():
        # non-field errors
        if field in ("non_field_errors", "__all__"):
            form.add_error(None, " ".join([str(m) for m in messages]))
            continue

        # nested dict case: e.g. {"delivery": {"delivery_time": ["..."]}}
        if isinstance(messages, dict):
            for subfield, submessages in messages.items():
                # map nested "delivery.delivery_time" -> your form field "delivery_time"
                mapped = subfield if field == "delivery" else f"{field}_{subfield}"
                # If your form field is exactly "delivery_time", this works:
                if mapped not in form.fields and subfield in form.fields:
                    mapped = subfield
                for m in (submessages if isinstance(submessages, list) else [submessages]):
                    form.add_error(mapped if mapped in form.fields else None, str(m))
            continue

        # list or single message at top-level
        for m in (messages if isinstance(messages, list) else [messages]):
            form.add_error(field if field in form.fields else None, str(m))


# HTML form helper to create and order + delivery combination 
# this is used after POST is successful to show PATCH url for examiner to test 
@require_http_methods(["GET", "POST"])
def create_order_form(request):
    created_order_pretty = None
    patch_url = None

    # handle form submission 
    if request.method == "POST":
        form = CreateOrderForm(request.POST)
        # run django form validation 
        if form.is_valid():
            cd = form.cleaned_data
            # build payload that matches OrderCreateSerializer input schema 
            payload = {
                "order_id": cd["order_id"],
                "order_time": cd["order_time"],  # datetime 
                "customer_rating": cd.get("customer_rating"),
                "is_cancelled": bool(cd.get("is_cancelled")),
                "cancel_reason": (cd.get("cancel_reason") or "").strip() or None,

                # top-level fields (must match OrderCreateSerializer)
                "city": cd["city"],
                "state": cd["state"],
                "latitude": cd.get("latitude"),
                "longitude": cd.get("longitude"),

                # serializer expects a string
                "restaurant": cd["restaurant_name"],

                # nested delivery dict matches serializer
                "delivery": {
                    "delivery_time": cd.get("delivery_time"),  # datetime or None
                    "delivery_duration_min": cd["delivery_duration_min"],
                },
            }

            # validate the payload using DRF serializer 
            serializer = OrderCreateSerializer(data=payload)

            if serializer.is_valid():
                order = serializer.save()

                # Convert created order to dict (DRF serializer output)
                created_order_dict = OrderSerializer(order).data

                # Pretty JSON string for <pre>
                created_order_pretty = json.dumps(created_order_dict, indent=2, default=str)

                # Build PATCH URL using the created delivery id (if present)
                patch_url = None
                if isinstance(created_order_dict, dict):
                    delivery = created_order_dict.get("delivery")
                    if isinstance(delivery, dict):
                        delivery_id = delivery.get("id")
                        if delivery_id is not None:
                            patch_url = f"/api/deliveries/{delivery_id}/"

            else:
                # If fails, map errors into Django form errors to show meaningful validation message 
                _attach_serializer_errors_to_form(form, serializer.errors)


    else:
        # show empty form with a sensible current order time 
        form = CreateOrderForm(
            initial={"order_time": timezone.now().strftime("%Y-%m-%d %H:%M")}
        )

    # render template with form, json and patch url 
    return render(
        request,
        "midterm_api/create_order_form.html",
        {
            "form": form,
            "created_order_pretty": created_order_pretty,
            "patch_url":patch_url,
        },
    )


@require_http_methods(["GET", "POST"])
def cancel_order_form(request):
    """
    HTML Form for Endpoint 6 (soft delete).
    Cancels an order by setting:
      - is_cancelled=True
      - cancel_reason
      - cancelled_at=now
    Blocks if delivery.status == delivered
    """
    result_pretty = None
    error_message = None

    if request.method == "POST":
        # binds form to POST data 
        form = CancelOrderForm(request.POST)

        if form.is_valid():
            order_id = form.cleaned_data["order_id"].strip()
            reason = (form.cleaned_data.get("cancel_reason") or "").strip() or "Cancelled by user"

            # Find order by order id 
            try:
                order = Order.objects.select_related("delivery").get(order_id=order_id)
            except Order.DoesNotExist:
                form.add_error("order_id", f"Order not found: {order_id}")
            else:
                # Try get delivery 
                try:
                    delivery = getattr(order,"delivery",None) 
                except Delivery.DoesNotExist:
                    delivery = None

                # Block cancellation if delivered
                if delivery is not None and delivery.status == Delivery.STATUS_DELIVERED:
                    error_message = "Cannot cancel an order that is already delivered."
                else:
                    # Apply soft cancel to update fields rather than deleting the row
                    order.is_cancelled = True
                    order.cancel_reason = reason
                    order.cancelled_at = timezone.now()
                    order.is_completed = False
                    order.save()

                    # keep delivery consistent
                    if delivery is not None:
                        delivery.status = Delivery.STATUS_ASSIGNED
                        delivery.delivery_time = None
                        delivery.save()

                    # Build pretty JSON response
                    result_dict = {
                        "message": "Order cancelled (soft delete)",
                        "order_id": order.order_id,
                        "cancel_reason": reason,
                        "cancelled_at": str(order.cancelled_at),
                        "blocked_if_delivered": True,
                    }
                    result_pretty = json.dumps(result_dict, indent=2, default=str)

    else:
        form = CancelOrderForm()

    # render template with form, result for successful cancellation, error for failed cancellation 
    return render(
        request,
        "midterm_api/cancel_order_form.html",
        {
            "form": form,
            "result_pretty": result_pretty,
            "error_message": error_message,
        },
    )
