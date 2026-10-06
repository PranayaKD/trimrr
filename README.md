# Trimrr - High-Throughput URL Shortener & Analytics SaaS

[![Django](https://img.shields.io/badge/Django-5.2+-092e20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-JWT-a30000?style=for-the-badge&logo=django&logoColor=white)](https://www.django-rest-framework.org/)
[![Redis](https://img.shields.io/badge/Cache-Redis-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![Celery](https://img.shields.io/badge/Queue-Celery-37814A?style=for-the-badge&logo=celery&logoColor=white)](https://docs.celeryq.dev/)
[![Razorpay](https://img.shields.io/badge/Subscriptions-Razorpay-0c2340?style=for-the-badge&logo=razorpay&logoColor=white)](https://razorpay.com/)
[![Railway](https://img.shields.io/badge/Deploy-Railway-0B0D0E?style=for-the-badge&logo=railway&logoColor=white)](https://railway.app/)

🔗 **Live Demo**: [https://trimrr.up.railway.app](https://trimrr.up.railway.app) | 📂 **GitHub**: [https://github.com/PranayaKD/trimrr](https://github.com/PranayaKD/trimrr)

## 1. Project Overview
Trimrr is a high-throughput URL shortening and analytics platform engineered to handle sub-millisecond redirection workloads, dynamic QR code synthesis, and clickstream intelligence. The architecture decouples the read-heavy redirection pipeline from write-intensive analytics logging via Redis caching and background worker queues, complemented by JWT-secured REST APIs and Razorpay subscription monetization.

## 2. Tech Stack
- Python 3.12 / 3.13
- Django 5.2+
- Django REST Framework (DRF)
- djangorestframework-simplejwt (JWT Authentication)
- PostgreSQL (via psycopg2-binary and dj-database-url)
- Redis & django-redis (Two-tier caching layer)
- Celery (Distributed asynchronous background task execution)
- Razorpay Python SDK (Subscription and order management)
- Django-Allauth (Google OAuth 2.0)
- QRCode & Pillow (Dynamic vector QR code generation)
- WhiteNoise with Brotli (Static asset pipeline)
- Python-Decouple (Environment configuration management)

## 3. Architecture
The application separates high-velocity redirect execution, asynchronous analytics processing, REST API surfaces, and billing services into modular Django apps:

```
trimrr/
├── manage.py                   # Django administration utility
├── Procfile                    # Web and worker process definitions
├── requirements.txt            # Project dependencies
├── .env.example                # Environment variables template
├── runtime.txt                 # Python runtime version
├── trimrrsite/                 # Root project configuration
│   ├── settings.py             # Settings, caching, Celery & JWT configuration
│   ├── urls.py                 # Central URL routing and API route registration
│   ├── wsgi.py                 # WSGI application entry point
│   └── asgi.py                 # ASGI application entry point
├── core/                       # Core link shortening & redirection domain
│   ├── models.py               # ShortenedLink model with indexing
│   ├── serializers.py          # DRF serializers for link lifecycle
│   ├── tasks.py                # Asynchronous Celery tasks (click logger, email)
│   ├── urls.py                 # Web template routes and short code resolver
│   └── views/                  # Modular view controllers
│       ├── redirect.py         # Sub-millisecond cached redirection engine
│       ├── api.py              # REST API ViewSets for link CRUD and stats
│       ├── pages.py            # Dashboard, pricing, and settings view controllers
│       ├── qr.py               # Standalone QR code streaming generator
│       └── helpers.py          # URL safety checks, validation, and safe cache utilities
├── analytics/                  # Clickstream telemetry
│   ├── models.py               # ClickEvent persistence model
│   └── serializers.py          # Serialization for analytics charts
├── accounts/                   # User identity and profile management
│   ├── views.py                # JWT auth endpoints and profile management
│   ├── forms.py                # Signup and authentication forms
│   └── adapters.py             # Custom allauth account adapter
├── payments/                   # Subscription and payment operations
│   ├── models.py               # Subscription and PaymentTransaction models
│   ├── views.py                # Razorpay order generation and HMAC webhook handlers
│   └── urls.py                 # Payment routes
├── static/                     # CSS stylesheets, JavaScript, and imagery
└── templates/                  # Server-side HTML templates (Tailwind / Bootstrap)
```

## 4. Features
- **Low-Latency Redirection Engine**: Optimized URL resolution checking Redis cache before querying PostgreSQL with sub-second execution.
- **Asynchronous Click Telemetry**: Offloads user agent parsing, IP detection, and referrer extraction to Celery workers to keep redirects non-blocking.
- **Self-Healing Graceful Fallbacks**: Dynamic startup probing that automatically switches to local memory caching and synchronous execution if Redis is unavailable.
- **RESTful API Surface**: Endpoints for link creation, alias customization, expiration setting, status toggling, and granular click metrics.
- **Dynamic QR Code Synthesis**: In-memory generation and delivery of PNG QR codes for any shortened link without disk persistence overhead.
- **Security & Safety Guardrails**: Built-in validation blocking localhost loops, reserved system routes, and malicious URI schemes.
- **Dual-Mode Authentication**: Token-based JWT authentication for API integrations alongside session-based Google OAuth / email authentication for web portals.
- **Razorpay Subscription Gateway**: Automated order creation, client-side checkout integration, and server-side HMAC signature verification for Pro tier upgrades.
- **Interactive Analytics Visualizations**: Aggregated daily click histories, device breakdowns, browser distributions, and top referrers.

## 5. Database Design
- **ShortenedLink** (`core.models.ShortenedLink`)
  - `owner`: ForeignKey(`settings.AUTH_USER_MODEL`, on_delete=CASCADE, null=True, blank=True, related_name='links')
  - `original_url`: URLField(max_length=10000)
  - `short_code`: CharField(max_length=20, unique=True, db_index=True)
  - `custom_alias`: CharField(max_length=50, unique=True, null=True, blank=True, db_index=True)
  - `title`: CharField(max_length=255, blank=True)
  - `created_at`: DateTimeField(default=timezone.now)
  - `updated_at`: DateTimeField(auto_now=True)
  - `expires_at`: DateTimeField(null=True, blank=True)
  - `is_active`: BooleanField(default=True)
  - Index: `models.Index(fields=['short_code', 'is_active'])`

- **ClickEvent** (`analytics.models.ClickEvent`)
  - `link`: ForeignKey(`ShortenedLink`, on_delete=CASCADE, related_name='clicks')
  - `timestamp`: DateTimeField(auto_now_add=True)
  - `ip_address`: GenericIPAddressField(null=True, blank=True)
  - `user_agent`: TextField(null=True, blank=True)
  - `device`: CharField(max_length=50, null=True, blank=True)
  - `browser`: CharField(max_length=50, null=True, blank=True)
  - `referrer`: URLField(max_length=2048, null=True, blank=True)
  - `country`: CharField(max_length=100, null=True, blank=True)
  - `city`: CharField(max_length=100, null=True, blank=True)

- **Subscription** (`payments.models.Subscription`)
  - `user`: OneToOneField(`settings.AUTH_USER_MODEL`, on_delete=CASCADE, related_name='subscription')
  - `plan`: CharField(max_length=20, choices=[('free', 'Free'), ('pro', 'Pro')], default='free')
  - `razorpay_customer_id`: CharField(max_length=255, null=True, blank=True)
  - `is_active`: BooleanField(default=True)
  - `current_period_start`: DateTimeField(default=timezone.now)
  - `current_period_end`: DateTimeField(null=True, blank=True)

- **PaymentTransaction** (`payments.models.PaymentTransaction`)
  - `user`: ForeignKey(`settings.AUTH_USER_MODEL`, on_delete=CASCADE, related_name='transactions')
  - `razorpay_order_id`: CharField(max_length=255, unique=True)
  - `razorpay_payment_id`: CharField(max_length=255, null=True, blank=True)
  - `razorpay_signature`: CharField(max_length=512, null=True, blank=True)
  - `amount`: DecimalField(max_digits=10, decimal_places=2)
  - `status`: CharField(max_length=50, default='created')
  - `created_at`: DateTimeField(auto_now_add=True)

## 6. API Endpoints
- POST /api/auth/register/ — Register new user account via API — auth required: no
- POST /api/auth/login/ — Obtain JWT Access & Refresh token pair — auth required: no
- POST /api/auth/token/refresh/ — Refresh an expired JWT access token — auth required: no
- GET, PUT /api/auth/profile/ — Retrieve and update user profile details — auth required: yes (JWT)
- POST /api/auth/forgot-password/ — Request password reset email dispatch — auth required: no
- POST /api/auth/reset-password/ — Submit new password with reset token — auth required: no
- GET /api/links/ — List all shortened links owned by authenticated user — auth required: yes (JWT)
- POST /api/links/ — Create a new shortened link with optional custom alias — auth required: yes (JWT)
- GET /api/links/<short_code>/ — Retrieve details for a specific shortened link — auth required: yes (JWT)
- PATCH /api/links/<short_code>/ — Toggle active status of a shortened link — auth required: yes (JWT)
- DELETE /api/links/<short_code>/ — Delete a shortened link and clear cache — auth required: yes (JWT)
- GET /api/links/<short_code>/stats/ — Get aggregated click analytics and timeline — auth required: yes (JWT)
- POST /payments/checkout/ — Create Razorpay order for Pro subscription — auth required: yes (Session)
- POST /payments/callback/ — Verify Razorpay signature and activate subscription — auth required: yes (Session)
- GET / — Landing page and instant guest URL shortener — auth required: no
- GET /dashboard/ — User analytics dashboard and quick stats — auth required: yes (Session)
- GET /dashboard/links/ — Paginated links management table — auth required: yes (Session)
- GET /dashboard/settings/ — User account settings and API token controls — auth required: yes (Session)
- GET /dashboard/stats/ — JSON overview statistics for dashboard charts — auth required: yes (Session)
- GET /analytics/<short_code>/ — Detailed single-link analytics view — auth required: yes (Session)
- POST /delete-link/<pk>/ — Delete link from web dashboard — auth required: yes (Session)
- GET /pricing/ — SaaS pricing tier comparison page — auth required: no
- GET /qr/ — Standalone interactive QR code tool — auth required: no
- GET /qr-image/ — Direct stream of generated PNG QR image — auth required: no
- GET /privacy/ — Privacy policy document — auth required: no
- GET /terms/ — Terms of service document — auth required: no
- GET /contact/ — Contact support form — auth required: no
- GET /<short_code>/ — High-speed redirection resolver — auth required: no

## 7. Authentication
Trimrr implements a dual-layer authentication architecture tailored for both human users and headless API consumers:
1. **JSON Web Token (JWT) Authentication**:
   - Used for all `/api/*` endpoints.
   - Built on `rest_framework_simplejwt`.
   - Access tokens have a 60-minute lifetime, and refresh tokens have a 7-day lifetime with automatic token rotation and blacklisting enabled upon rotation.
2. **Session Authentication & Social Auth**:
   - Used for web dashboard views (`/dashboard/*`).
   - Integrated with `django-allauth` for Google OAuth 2.0 Single Sign-On and username/email credential flows.
   - Includes custom `TrimrrAccountAdapter` for smooth signups and redirection handling.

## 8. Key Engineering Decisions
- **Two-Tier Redis Caching Strategy with 24-Hour TTL**:
  - *Problem*: High-volume redirect requests querying PostgreSQL on every hit cause connection exhaustion and high latency.
  - *Implementation*: Implemented `safe_cache_get` and `safe_cache_set` in `core/views/redirect.py`. On request, Redis is checked first; on a cache miss, the target URL is queried from DB using `.only('original_url', 'custom_alias', 'expires_at')` and cached for 86,400 seconds (24 hours).
  - *Rationale*: Delivers sub-millisecond response times for redirect traffic while bypassing relational database overhead.
- **Asynchronous Click Telemetry with Celery**:
  - *Problem*: Synchronously parsing HTTP headers, performing GeoIP lookups, and writing `ClickEvent` records on every redirect degrades redirect performance.
  - *Implementation*: `LinkRedirectView` dispatches `log_click.delay(short_code, ip, ua, ref)` to background Celery workers. If the message broker is unreachable, it automatically falls back to safe execution without crashing the redirection.
  - *Rationale*: Eliminates write latency from the critical redirect path, guaranteeing 99.9th percentile redirect speed.
- **Bounded Collision-Resistant Short Code Generation**:
  - *Problem*: Naive random short code generators with infinite while-loops risk deadlock or thread stalls under high table volumes.
  - *Implementation*: `ShortenedLink.generate_code()` uses Python's `secrets.choice` across alphanumeric characters with a bounded retry limit (10 attempts). If collisions persist, it automatically increments the code length.
  - *Rationale*: Prevents unbounded CPU spin while ensuring cryptographically secure entropy.
- **Strict URL Safety & Redirect Loop Prevention**:
  - *Problem*: URL shorteners are common targets for redirect loops, localhost port scanning, and abuse.
  - *Implementation*: `validate_url_safety()` in `core/views/helpers.py` verifies URI scheme compliance, rejects private IP ranges and `localhost`, and prevents self-referencing redirect loops.
  - *Rationale*: Protects infrastructure and end users from malicious exploitation.

## 9. Environment Variables
- `SECRET_KEY`: Cryptographic signing key for Django sessions and token validation.
- `DEBUG`: Boolean flag controlling verbose error output (`True` for local dev, `False` for production).
- `ALLOWED_HOSTS`: Comma-delimited list of hostnames allowed to serve the application.
- `SECURE_SSL_REDIRECT`: Boolean flag to enforce HTTPS redirection in production environments.
- `DATABASE_URL`: Full connection URI for PostgreSQL database.
- `DB_NAME`: Database name (used when `DATABASE_URL` is omitted).
- `DB_USER`: Database user.
- `DB_PASSWORD`: Database user password.
- `DB_HOST`: Database host address (e.g., `localhost` or remote cloud host).
- `DB_PORT`: Database port (default: `5432`).
- `REDIS_URL`: Redis connection URI used for both Django caching and Celery broker.
- `EMAIL_HOST`: SMTP server host address (e.g., `smtp.gmail.com`).
- `EMAIL_PORT`: SMTP port (default: `587`).
- `EMAIL_USE_TLS`: Boolean flag enabling TLS on SMTP connections.
- `EMAIL_HOST_USER`: SMTP authentication username/email.
- `EMAIL_HOST_PASSWORD`: SMTP authentication application password.
- `DEFAULT_FROM_EMAIL`: Default sender header for transactional emails.
- `RAZORPAY_KEY_ID`: Razorpay public key identifier for payment checkouts.
- `RAZORPAY_KEY_SECRET`: Razorpay private secret key for signature verification.

## 10. Local Setup Instructions
Follow these steps to run Trimrr locally:

1. **Clone the repository**:
   ```bash
   git clone https://github.com/PranayaKD/trimrr.git
   cd trimrr
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python -m venv venv
   # On Windows:
   .\venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up the `.env` file**:
   ```bash
   cp .env.example .env
   ```
   Populate your `.env` with your database and API credentials. (If Redis is not running, the application will automatically fall back to local memory caching).

5. **Run database migrations**:
   ```bash
   python manage.py migrate
   ```

6. **Create an administrator superuser**:
   ```bash
   python manage.py createsuperuser
   ```

7. **Start Celery worker (Optional for background async processing)**:
   ```bash
   celery -A trimrrsite worker -l info
   ```

8. **Start the development server**:
   ```bash
   python manage.py runserver
   ```
   Access the platform at `http://127.0.0.1:8000/`.
