# CM3035 - Advanced Web Development Midterm (RESTful Web Application )
UOL ID: 230655876

### How to run the application 
1. Unzip the submitted archive
    - Extract zip file
    - navigate into project root where manage.py is located
2. Create and activate a virtual environment
    - macOS/Linux: 
        - python3 -m venv venv
        - source venv/bin/activate
    - Windows: 
        - python -m venv venv
        - venv\Scripts\activate
3. Install required dependencies
    - pip install -r requirements.txt
4. Apply database migrations
    - python manage.py migrate
5. If db.sqlite3 is deleted/not found, create user; Else Skip this step
    - python manage.py createsuperuser
    - type student (into username)
    - press enter to skip email
    - type 123 (into password)
    - type 123 (again)
    - press y to continue 
6. Load dataset into database. (the application includes a custom management command for bulk loading data.)
    - python manage.py load_delivery_data --path delivery_data_with_restaurants.csv
    - csv file for reference: delivery_data_with_restaurants.csv
7. Run development server
    - python manage.py runserver
8. Open browser and navigate to: http://127.0.0.1:8000/
9. Admin login 
    - credentials are displayed on the homepage and in the coursework report
10. Run unit test
    - python manage.py test 
---

### REST API Endpoints
#### GET `/api/analytics/restaurants`

**Purpose:**  
Shows how each restaurant is performing based on orders and deliveries.

**Key features:**
- **Filtering:** date range, city/state, cancellation status, rating band, delivery duration band
- **Aggregation:** total orders, average delivery time, average rating, cancellation rate
- **Relationships:** Restaurant ↔ Order ↔ Delivery ↔ Location
- **Time + location + category:**
  - time = order date
  - location = city/state
  - category = restaurant


#### GET `/api/analytics/cancellations`

**Purpose:**  
Analyses why and how often orders are cancelled.

**Key features:**
- **Filtering:** region, date range, delivery duration, optional restaurant
- **Aggregation:** cancellation count, cancellation rate,top cancellation reasons,average delivery duration
- **Relationships:** Location ↔ Restaurant ↔ Order ↔ Delivery
- **Time + location + category:**
  - time = order date
  - location = city/state
  - category = cancellation reason / restaurant


#### GET `/api/analytics/peak-hours`

**Purpose:**  
Identifies the busiest hours of the day for orders.

**Key features:**
- Groups orders by hour of the day
- Aggregates order count, average delivery duration,
  cancellation rate, and average rating
- Supports filtering by city/state and date range

#### POST `/api/orders`

**Purpose:**  
Creates a new order together with its delivery details.

**Key features:**
- Nested object creation (Order + Delivery)
- Cross-field validation:
  - delivery duration must be positive
  - delivery time must not be earlier than order time
  - cancelled orders must include a cancellation reason

#### PATCH `/api/deliveries/{id}`

**Purpose:**  
Updates the delivery status of an order.

**Business rules enforced:**
- Valid status transitions:
  `assigned → picked_up → delivered`
- Delivery time required when marking as delivered
- Delivery lateness computed using a defined rule
  (e.g. delivery duration greater than 45 minutes)

#### DELETE `/api/orders/{id}` 

**Purpose:**  
Cancels an order without removing it from the database.

**Why soft delete is used:**  
Cancelled orders are still valuable for analytics and auditing.

**Business rules:**
- Sets `is_cancelled`, `cancel_reason`, and `cancelled_at`
- Blocks cancellation if the delivery is already completed
  (returns HTTP 409 Conflict)

### Deployment
This application has also been deployed separately for demonstration purposes. 

Deployment URL: https://cm3035-awd-midterm.onrender.com 

The deployed version uses a production WSGI server and cloud hosting,
while the submitted ZIP is intended to be run locally using
`python manage.py runserver` as described above.

--- 

Notes
--- 
- Application uses SQLite3 as required 
- Project was developed using latest stable Python version available (3.14.0), with latest compatible version of Django (6.0) and Django REST Framework
- This submission includes a pre-populated db.sqlite3 file containing:
  - all dataset records
  - a pre-created Django admin user

