from __future__ import annotations

from datetime import timedelta
from rest_framework import status
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Location, Restaurant, Order, Delivery

# endpoint unit tests 
@override_settings(USE_TZ=True)
class APITestEndpoints(APITestCase):
    """
    This creates a small dataset that is stable and predictable,
    so tests can verify analytics counts, filters, and business rules.
    """

    API_PREFIX = "/api"  

    # test database is temporary and created and destroyed by django during test run 
    @classmethod
    def setUpTestData(cls) -> None:
        # 1) Location + Restaurant (shared across orders)
        cls.loc = Location.objects.create(
            city="Los Angeles",
            state="CA",
            latitude=34.0522,
            longitude=-118.2437,
        )
        cls.rest = Restaurant.objects.create(name="Tasty Bites", location=cls.loc)

        # 2) Choose a controlled time base (rounded to hour)
        base_time = timezone.now().replace(minute=0, second=0, microsecond=0)

        # Order 1: 10am, NOT cancelled, duration 35 (not late)
        cls.o1 = Order.objects.create(
            order_id="order-001",
            restaurant=cls.rest,
            order_time=base_time.replace(hour=10),
            customer_rating=5,
            is_cancelled=False,
            is_completed=True,
        )
        # Delivery linked via 1 to 1 field and foreign key 
        cls.d1 = Delivery.objects.create(
            order=cls.o1,
            status=Delivery.STATUS_ASSIGNED,
            delivery_time=base_time.replace(hour=10) + timedelta(minutes=35),
            delivery_duration_min=35,
            is_late=False,
        )

        # Order 2: 10am, cancelled, has cancel_reason
        cls.o2 = Order.objects.create(
            order_id="order-002",
            restaurant=cls.rest,
            order_time=base_time.replace(hour=10),
            customer_rating=4,
            is_cancelled=True,
            cancel_reason="Customer changed mind",
            cancelled_at=timezone.now(),
            is_completed=False,
        )
        cls.d2 = Delivery.objects.create(
            order=cls.o2,
            status=Delivery.STATUS_ASSIGNED,
            delivery_time=None,           # cancelled deliveries can have no time
            delivery_duration_min=20,
            is_late=False,
        )

        # Order 3: 11am, NOT cancelled, duration 50 (late by your rule > 45)
        cls.o3 = Order.objects.create(
            order_id="order-003",
            restaurant=cls.rest,
            order_time=base_time.replace(hour=11),
            customer_rating=3,
            is_cancelled=False,
            is_completed=True,
        )
        cls.d3 = Delivery.objects.create(
            order=cls.o3,
            status=Delivery.STATUS_ASSIGNED,
            delivery_time=base_time.replace(hour=11) + timedelta(minutes=50),
            delivery_duration_min=50,
            is_late=True,
        )

    def test_restaurant_analytics_status_schema_and_count(self) -> None:
        """
        Test 1) GET /api/analytics/restaurants/

        Checks:
        1) HTTP 200 OK
        2) Response is a list (per-restaurant rows)
        3) Row contains expected keys (schema)
        4) Correctness: order_count matches seeded data (3 orders)
        """
        url = f"{self.API_PREFIX}/analytics/restaurants/?city=Los%20Angeles&state=CA"

        # Make request
        resp = self.client.get(url)

        # 1) Status code
        self.assertEqual(resp.status_code, 200)

        # 2) Response type
        payload = resp.json()
        self.assertIsInstance(payload, list)
        self.assertGreaterEqual(len(payload), 1)

        # 3) Schema / keys
        row = payload[0]
        expected_keys = [
            "restaurant_pk",
            "restaurant_name",
            "order_count",
            "avg_delivery_duration",
            "avg_customer_rating",
            "cancel_rate",
        ]
        for key in expected_keys:
            self.assertIn(key, row)

        # 4) Correctness: 3 orders for "Tasty Bites"
        self.assertEqual(row["restaurant_name"], "Tasty Bites")
        self.assertEqual(row["order_count"], 3)

    def test_cancellation_analytics_status_schema_and_rate(self) -> None:
        """
        Test 2) GET /api/analytics/cancellations/

        Checks:
        1) HTTP 200 OK
        2) Response is a dict
        3) Required keys exist
        4) Correctness:
           - total_orders == 3
           - cancellation_count == 1
           - cancellation_rate == 1/3
           - top_cancel_reasons includes "Customer changed mind"
        """
        url = f"{self.API_PREFIX}/analytics/cancellations/?city=Los%20Angeles&state=CA"
        resp = self.client.get(url)

        # 1) Status code
        self.assertEqual(resp.status_code, 200)

        # 2) Parse JSON payload
        payload = resp.json()
        self.assertIsInstance(payload, dict)

        # 3) Schema 
        expected_keys = [
            "total_orders",
            "cancellation_count",
            "cancellation_rate",
            "top_cancel_reasons",
            "avg_duration_cancelled",
            "avg_duration_not_cancelled",
        ]
        for key in expected_keys:
            self.assertIn(key, payload)

        # 4) Correctness checks based on setUpTestData:
        # seeded 3 orders total; exactly 1 is cancelled.
        self.assertEqual(payload["total_orders"], 3)
        self.assertEqual(payload["cancellation_count"], 1)

        # cancellation_rate should be 1/3 (allow tiny float rounding)
        self.assertAlmostEqual(payload["cancellation_rate"], 1 / 3, places=6)

        # top_cancel_reasons should include our seeded reason
        reasons = payload["top_cancel_reasons"]
        self.assertIsInstance(reasons, list)
        self.assertTrue(
            any(r.get("cancel_reason") == "Customer changed mind" for r in reasons),
            msg=f"Expected cancel_reason 'Customer changed mind' in {reasons}",
        )

    def test_peak_hours_grouping_counts(self) -> None:
        """
        Test 3) GET /api/analytics/peak-hours/

        Checks:
        1) HTTP 200 OK
        2) Response is a list of rows grouped by hour
        3) Correctness based on setUpTestData:
           - hour 10 has 2 orders
           - hour 11 has 1 order
        """
        url = f"{self.API_PREFIX}/analytics/peak-hours/?city=Los%20Angeles&state=CA"
        resp = self.client.get(url)

        # 1) Status code
        self.assertEqual(resp.status_code, 200)

        # 2) Parse JSON payload
        payload = resp.json()
        self.assertIsInstance(payload, list)
        self.assertGreaterEqual(len(payload), 1)

        # Build a dict: hour -> order_count
        hour_counts = {row["hour"]: row["order_count"] for row in payload}

        # 3) Correctness
        self.assertEqual(hour_counts.get(10), 2)
        self.assertEqual(hour_counts.get(11), 1)

    def test_post_create_order_valid_creates_order_and_delivery(self) -> None:
        """
        Test 4) POST /api/orders/ with a valid payload.

        Checks:
        1) HTTP 201 Created
        2) Response schema includes order_id + nested delivery with an id
        3) Order exists in DB
        4) Delivery exists in DB and is linked to the Order
        """
        url = f"{self.API_PREFIX}/orders/"

        # Use timezone-aware times 
        now = timezone.now()
        payload = {
            # Required by OrderCreateSerializer
            "order_id": "test-order-999",
            "order_time": now.isoformat(),
            "customer_rating": 5,
            "is_cancelled": False,
            "cancel_reason": None,

            # Location fields (serializer expects top-level city/state/lat/long)
            "city": "Los Angeles",
            "state": "CA",
            "latitude": 34.0522,
            "longitude": -118.2437,

            # Restaurant name (serializer expects string)
            "restaurant": "Tasty Bites",

            # Nested delivery dict (must match your serializer input shape)
            "delivery": {
                "delivery_time": (now + timedelta(minutes=40)).isoformat(),
                "delivery_duration_min": 40,
            },
        }

        # Send JSON request
        resp = self.client.post(url, data=payload, format="json")

        # 1) Status
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        # 2) Response schema
        data = resp.json()
        self.assertIn("order_id", data)
        self.assertEqual(data["order_id"], "test-order-999")

        self.assertIn("delivery", data)
        self.assertIsInstance(data["delivery"], dict)
        self.assertIn("id", data["delivery"])  # key for PATCH testing later

        # 3) DB: Order created
        self.assertTrue(Order.objects.filter(order_id="test-order-999").exists())

        # 4) DB: Delivery created and linked
        self.assertTrue(Delivery.objects.filter(order__order_id="test-order-999").exists())

    def test_post_create_order_invalid_cancelled_requires_reason(self) -> None:
        """
        Test 4) POST /api/orders/ with an invalid payload.

        Invalid rule:
        - If is_cancelled=True, cancel_reason must be provided.

        Checks:
        1) HTTP 400 Bad Request
        2) Error response includes cancel_reason (or non_field_errors)
        3) Order is NOT created in DB
        """
        url = f"{self.API_PREFIX}/orders/"
        now = timezone.now()

        payload = {
            "order_id": "test-order-bad-001",
            "order_time": now.isoformat(),
            "customer_rating": 4,
            "is_cancelled": True,
            # cancel_reason intentionally omitted (invalid)

            "city": "Los Angeles",
            "state": "CA",
            "latitude": 34.0522,
            "longitude": -118.2437,
            "restaurant": "Tasty Bites",

            "delivery": {
                "delivery_time": None,
                "delivery_duration_min": 20,
            },
        }

        resp = self.client.post(url, data=payload, format="json")

        # 1) Status
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        # 2) Error schema
        err = resp.json()
        self.assertIsInstance(err, dict)

        self.assertTrue(
            ("cancel_reason" in err) or ("non_field_errors" in err),
            msg=f"Expected cancel_reason/non_field_errors in response, got: {err}",
        )

        # 3) DB: Order should not exist
        self.assertFalse(Order.objects.filter(order_id="test-order-bad-001").exists())


    def test_patch_delivery_transition_to_picked_up(self) -> None:
        """
        Test 5) PATCH /api/deliveries/<pk>/ with status='picked_up'.

        Checks:
        1) HTTP 200 OK
        2) Response contains status = picked_up
        3) DB updates: delivery.status becomes picked_up
        """
        url = f"{self.API_PREFIX}/deliveries/{self.d1.pk}/"

        resp = self.client.patch(url, data={"status": "picked_up"}, format="json")

        # 1) Status code
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # 2) Response content (your view returns a dict with "status")
        data = resp.json()
        self.assertIn("status", data)
        self.assertEqual(data["status"], "picked_up")

        # 3) DB updated
        self.d1.refresh_from_db()
        self.assertEqual(self.d1.status, Delivery.STATUS_PICKED_UP)

    def test_patch_delivery_delivered_requires_delivery_time(self) -> None:
        """
        Test 5) PATCH /api/deliveries/<pk>/ attempting to set status='delivered'
        WITHOUT providing delivery_time.

        Expected:
        - HTTP 400 Bad Request (validation error)
        """
        url = f"{self.API_PREFIX}/deliveries/{self.d2.pk}/"

        # Intentionally missing delivery_time (invalid)
        resp = self.client.patch(url, data={"status": "delivered"}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        err = resp.json()
        self.assertIsInstance(err, dict)

    def test_patch_delivery_delivered_success(self) -> None:
        """
        Test 5) PATCH /api/deliveries/<pk>/
        To mark a delivery as delivered, your serializer requires proper transitions:
          assigned -> picked_up -> delivered

        This test performs BOTH PATCH calls and verifies:
        - HTTP 200 for both
        - DB status and delivery_time updated
        """
        url = f"{self.API_PREFIX}/deliveries/{self.d2.pk}/"

        # Step A: assigned -> picked_up (required transition)
        resp1 = self.client.patch(url, data={"status": "picked_up"}, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Step B: picked_up -> delivered (now valid), requires delivery_time
        delivered_time = timezone.now().isoformat()
        resp2 = self.client.patch(
            url,
            data={"status": "delivered", "delivery_time": delivered_time},
            format="json",
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)

        # Check DB
        self.d2.refresh_from_db()
        self.assertEqual(self.d2.status, Delivery.STATUS_DELIVERED)
        self.assertIsNotNone(self.d2.delivery_time)

    def test_delete_soft_cancel_success(self) -> None:
        """
        Test 6) DELETE /api/orders/<order_id>/ for soft-cancelling an order.

        Checks:
        1) HTTP 200 OK
        2) DB updated: is_cancelled=True, cancelled_at set, cancel_reason saved,
           is_completed=False
        """
        url = f"{self.API_PREFIX}/orders/{self.o3.order_id}/"

        resp = self.client.delete(
            url,
            data={"cancel_reason": "Testing cancel"},
            format="json",
        )

        # 1) Status
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # 2) DB updated
        self.o3.refresh_from_db()
        self.assertTrue(self.o3.is_cancelled)
        self.assertEqual(self.o3.cancel_reason, "Testing cancel")
        self.assertIsNotNone(self.o3.cancelled_at)
        self.assertFalse(self.o3.is_completed)

    def test_delete_blocks_if_already_delivered(self) -> None:
        """
        Test 6) DELETE /api/orders/<order_id>/ is blocked if delivery.status == delivered.

        Steps:
        1) Force an existing delivery to 'delivered'
        2) Attempt DELETE
        Expected:
        - HTTP 409 Conflict
        - Response contains 'detail'
        """
        # Force delivered state for order1's delivery
        self.d1.status = Delivery.STATUS_DELIVERED
        self.d1.delivery_time = timezone.now()
        self.d1.save()

        url = f"{self.API_PREFIX}/orders/{self.o1.order_id}/"
        resp = self.client.delete(url, data={"cancel_reason": "Should be blocked"}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)

        data = resp.json()
        self.assertIn("detail", data)
