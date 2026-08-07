import csv
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from midterm_api.models import Delivery, Location, Order, Restaurant


def parse_bool(value: Any) -> bool:
    """Convert common CSV boolean encodings into a Python bool."""
    if value is None:
        return False
    s = str(value).strip().lower()
    return s in {"1", "true", "t", "yes", "y"}


def parse_float(value: Any) -> Optional[float]:
    """Convert CSV value into float, returning None if blank."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_int(value: Any) -> Optional[int]:
    """Convert CSV value into int, returning None if blank/invalid."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def parse_dt(value: Any) -> Optional[datetime]:
    """
    Parse datetime from CSV.
    Tries Django's parse_datetime first; if that fails, tries common formats.
    Returns None if blank.
    """
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return None

    dt = parse_datetime(s)
    if dt is not None:
        # if timezone has no info, make it use current timezone.
        if timezone.is_naive(dt):
            return timezone.make_aware(dt, timezone.get_current_timezone())
        return dt

    # Fallback formats
    fmts = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
    ]
    for fmt in fmts:
        try:
            dt2 = datetime.strptime(s, fmt)
            return timezone.make_aware(dt2, timezone.get_current_timezone())
        except ValueError:
            continue

    return None


class Command(BaseCommand):
    """
    Bulk loads delivery_data_with_restaurants.csv into the SQLite database.

    Normalises the single CSV into relational tables:
    Location, Restaurant, Order, Delivery

    """

    help = "Load delivery dataset CSV into Location/Restaurant/Order/Delivery tables."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--path",
            required=True,
            help="Path to the CSV file",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete existing rows from Delivery/Order/Restaurant/Location before loading.",
        )

    #if an error occurs, database returns to orignal state 
    @transaction.atomic
    def handle(self, *args, **options) -> None:
        csv_path = Path(options["path"])
        if not csv_path.exists():
            raise CommandError(f"CSV not found: {csv_path}")

        if options["clear"]:
            # Clear in dependency order
            Delivery.objects.all().delete()
            Order.objects.all().delete()
            Restaurant.objects.all().delete()
            Location.objects.all().delete()
            self.stdout.write(self.style.WARNING("Cleared existing data."))

        # 1)read CSV rows into memory 
        rows = []
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            expected = {
                "order_id",
                "order_time",
                "delivery_time",
                "delivery_duration_min",
                "city",
                "state",
                "latitude",
                "longitude",
                "restaurant",
                "is_canceled",
                "cancel_reason",
                "customer_rating",
            }
            missing = expected - set(reader.fieldnames or [])
            if missing:
                raise CommandError(f"CSV missing columns: {sorted(missing)}")

            for r in reader:
                rows.append(r)

        if not rows:
            self.stdout.write(self.style.WARNING("No rows found in CSV. Nothing to load."))
            return

        # 2) build unique Location objects
        location_key_set = set()
        for r in rows:
            city = (r.get("city") or "").strip()
            state = (r.get("state") or "").strip()
            lat = parse_float(r.get("latitude"))
            lon = parse_float(r.get("longitude"))
            location_key_set.add((city, state, lat, lon))

        location_objs = [
            Location(city=city, state=state, latitude=lat, longitude=lon)
            for (city, state, lat, lon) in location_key_set
        ]

        # bulk_create + ignore_conflicts allows re-running the loader safely
        Location.objects.bulk_create(location_objs, ignore_conflicts=True)

        # Build lookup dict: (city,state,lat,lon) -> Location instance (with id)
        locations: Dict[Tuple[str, str, Optional[float], Optional[float]], Location] = {}
        for loc in Location.objects.all():
            key = (loc.city, loc.state, loc.latitude, loc.longitude)
            locations[key] = loc

        # 3) build unique Restaurant objects (keyed by name + location)
        restaurant_key_set = set()
        for r in rows:
            name = (r.get("restaurant") or "").strip()
            city = (r.get("city") or "").strip()
            state = (r.get("state") or "").strip()
            lat = parse_float(r.get("latitude"))
            lon = parse_float(r.get("longitude"))
            loc = locations[(city, state, lat, lon)]
            restaurant_key_set.add((name, loc.pk))

        restaurant_objs = [
            Restaurant(name=name, location_id=loc_id)
            for (name, loc_id) in restaurant_key_set
        ]
        Restaurant.objects.bulk_create(restaurant_objs, ignore_conflicts=True)

        # Build lookup dict: (name, location_id) -> Restaurant
        restaurants: Dict[Tuple[str, int], Restaurant] = {}
        for res in Restaurant.objects.select_related("location").all():
            restaurants[(res.name, res.location.pk)] = res

        # 4) create Orders + Deliveries 
        order_objs = []
        delivery_objs = []

        bad_rows = 0
        for r in rows:
            order_id = (r.get("order_id") or "").strip()
            if not order_id:
                bad_rows += 1
                continue


            order_time = parse_dt(r.get("order_time"))
            if order_time is None:
                bad_rows += 1
                continue

            delivery_time = parse_dt(r.get("delivery_time"))
            duration = parse_int(r.get("delivery_duration_min"))
            is_cancelled = parse_bool(r.get("is_canceled"))

            if duration is None:
                if is_cancelled: 
                    duration = 0 
                else:
                    bad_rows += 1
                    continue

            city = (r.get("city") or "").strip()
            state = (r.get("state") or "").strip()
            lat = parse_float(r.get("latitude"))
            lon = parse_float(r.get("longitude"))
            loc = locations[(city, state, lat, lon)]

            restaurant_name = (r.get("restaurant") or "").strip()
            restaurant = restaurants[(restaurant_name, loc.pk)]

            is_cancelled = parse_bool(r.get("is_canceled"))
            cancel_reason = (r.get("cancel_reason") or "").strip()
            if cancel_reason == "":
                cancel_reason = None

            rating = parse_float(r.get("customer_rating"))

            #soft-delete: if the row is cancelled, store a cancelled_at timestamp.
            cancelled_at = order_time if is_cancelled else None

            #mark as completed if a delivery_time exists and the order is not cancelled.
            is_completed = bool(delivery_time) and not is_cancelled

            order_objs.append(
                Order(
                    order_id=order_id,
                    restaurant=restaurant,
                    order_time=order_time,
                    is_cancelled=is_cancelled,
                    cancel_reason=cancel_reason,
                    cancelled_at=cancelled_at,
                    customer_rating=rating,
                    is_completed=is_completed,
                )
            )

            # Initial delivery status:
            # - cancelled orders are kept as 'assigned' (not delivered)
            # - delivered if delivery_time exists and not cancelled
            # - otherwise assigned
            if is_cancelled:
                status = Delivery.STATUS_ASSIGNED
            elif delivery_time is not None:
                status = Delivery.STATUS_DELIVERED
            else:
                status = Delivery.STATUS_ASSIGNED

            # is_late time window: duration > 45 minutes
            is_late = duration > 45

            delivery_objs.append(
                Delivery(
                    order_id=order_id,  
                    delivery_time=delivery_time,
                    delivery_duration_min=duration,
                    status=status,
                    is_late=is_late,
                )
            )

        # insert Orders first
        Order.objects.bulk_create(order_objs, ignore_conflicts=True)

        # IMPORTANT: Order PK is order_id (string), so NO "id" exists.
        # We only need to ensure we don't insert Deliveries for Orders that weren't created/skipped.
        existing_order_ids = set(
            Order.objects.values_list("order_id", flat=True)
        )

        delivery_objs_fixed = []
        for d in delivery_objs:
            csv_order_id = d.order_id  # this is the FK raw value for Delivery.order
            if csv_order_id not in existing_order_ids:
                bad_rows += 1
                continue
            # d.order_id is already the correct PK type (string), keep it
            delivery_objs_fixed.append(d)

        # Insert Deliveries
        Delivery.objects.bulk_create(delivery_objs_fixed, ignore_conflicts=True)


        # Output
        self.stdout.write(self.style.SUCCESS(f"Loaded rows: {len(rows)}"))
        if bad_rows:
            self.stdout.write(self.style.WARNING(f"Skipped bad rows: {bad_rows}"))
            
        #summary to validate data is loaded 
        self.stdout.write(
            f"Locations: {Location.objects.count()} | "
            f"Restaurants: {Restaurant.objects.count()} | "
            f"Orders: {Order.objects.count()} | "
            f"Deliveries: {Delivery.objects.count()}"
        )
