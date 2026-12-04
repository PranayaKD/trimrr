<div align="center">

<!-- 3D Header Banner -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=12,18,24&height=220&section=header&text=Trimrr&fontSize=68&fontColor=F8FAFC&animation=fadeIn&desc=URL%20Shortener%2C%20Tracked%20QR%20and%20Real-Time%20Analytics%20Platform&descSize=18&descAlignY=72&descAlign=50" width="100%" alt="Trimrr Banner"/>

[![Live Demo](https://img.shields.io/badge/Live_App-trimrr--3e02.onrender.com-4F46E5?style=for-the-badge&logo=render&logoColor=white)](https://trimrr-3e02.onrender.com/)
[![Developer Portfolio](https://img.shields.io/badge/Developed%20by-PranayaKD-111111?style=for-the-badge&logo=googlechrome&logoColor=white)](https://pranayakd.in/)
[![GitHub Repo](https://img.shields.io/badge/Source_Code-PranayaKD%2Ftrimrr-111111?style=for-the-badge&logo=github&logoColor=white)](https://github.com/PranayaKD/trimrr)
[![Django](https://img.shields.io/badge/Django-6.0-092e20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-336791?style=for-the-badge&logo=postgresql&logoColor=white)](https://neon.tech/)
[![Tests](https://img.shields.io/badge/Pytest-Passing_%E2%9C%94-1D9E75?style=for-the-badge&logo=pytest&logoColor=white)](https://github.com/PranayaKD/trimrr)

<br/>

**A production-engineered link shortening, tracked QR code, and real-time click analytics platform built with Django, Neon PostgreSQL, and Redis.**  
Features unlimited guest links, tracked `/q/<code>/` QR scans, `/p/<slug>/` link-in-bio pages, interactive UTM builder, CSV/JSON analytics exports, automated link health checks, and `X-API-Key` REST APIs.

[Explore Live Demo](https://trimrr-3e02.onrender.com/) • [Launch Video](#-launch-video) • [API Endpoints](#-restful-api-endpoints) • [System Architecture](#-core-engineering-highlights)

</div>

---

## 📸 Visual Showcase & Previews

<div align="center">
  <h3>Desktop Hero &amp; Live Shortener</h3>
  <img src="./docs/images/trimrr_hero_preview.png" alt="Trimrr Desktop Hero" width="92%" style="border-radius: 12px; box-shadow: 0 12px 32px rgba(0,0,0,0.25);"/>
</div>

<br/>

<div align="center">
  <table width="100%">
    <tr>
      <td width="65%" align="center">
        <h4>Features, Interactive UTM Builder &amp; REST API</h4>
        <img src="./docs/images/trimrr_features_preview.png" alt="Trimrr Features Page" width="100%" style="border-radius: 8px;"/>
      </td>
      <td width="35%" align="center">
        <h4>Mobile-First Responsive Experience</h4>
        <img src="./docs/images/trimrr_mobile_preview.png" alt="Trimrr Mobile View" width="85%" style="border-radius: 8px;"/>
      </td>
    </tr>
  </table>
</div>

---

## 🎬 Launch Video

<div align="center">
  <img src="./assets/trimrr-launch.gif" alt="Trimrr Launch Video" width="92%" style="border-radius: 12px; box-shadow: 0 12px 32px rgba(0,0,0,0.25);"/>
</div>

---

## ⚡ Core Engineering Highlights

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                             TRIMRR ARCHITECTURE                             │
├───────────────────────┬──────────────────────────┬──────────────────────────┤
│    Redirect Engine    │    Analytics & Export    │     Security & Health    │
│  Dual-Key Cache       │  GeoIP + Device + UA     │  SSRF URL Validation     │
│  /q/<code>/ QR Scans  │  7-Day Chart.js Live     │  SHA-256 X-API-Key       │
│  /p/<slug>/ Bio Pages │  CSV & JSON Downloads    │  4xx/5xx Link Checker    │
└───────────────────────┴──────────────────────────┴──────────────────────────┘
```

- **Unlimited Guest Links & Custom Aliases**: Shorten links directly from the home page without signing up, or claim custom aliases and manage quotas when logged in.
- **Tracked QR Codes**: Generate instant PNG QR codes (`/qr-image/`) and track every physical scan via `/q/<code>/` in real time.
- **Link-in-Bio & Campaigns**: Publish clean `/p/<slug>/` bio pages and tag links with `utm_source`, `utm_medium`, and `utm_campaign` parameters.
- **Real-Time Analytics & Exports**: Inspect visitor country, city, device, browser, and top referrers, and download click logs as **CSV** or **JSON** (`/analytics/<code>/export/`).
- **Automated Link Health Checker**: On-demand and scheduled (`python manage.py check_link_health`) checks to flag broken (`4xx`/`5xx`) destination URLs.
- **Security & Billing**: SSRF protection blocking private/loopback IPs, SHA-256 hashed `X-API-Key` tokens, and HMAC-verified Razorpay billing webhooks.

---


## 🏗️ System Architecture Flow

```mermaid
graph TD
Client[Client Browser / Short Link Click] -->|1. HTTP Request| Nginx[Nginx / Gunicorn]
Nginx -->|2. Check Fast Cache| Redis[(Redis In-Memory Cache)]
Redis -->|3a. Cache Hit: sub-10ms| Redirect[Instant HTTP 302 Redirect]
Redis -->|3b. Cache Miss| Django[Django Core App]
Django -->|4. Read Original URL| Postgres[(PostgreSQL Database)]
Django -->|5. Async Analytics & Malware Scan| Celery[Celery Task Worker]
Celery -->|6. Aggregate Click Metrics| Postgres
```

---

## 🛠️ Complete Tech Stack

| Domain | Technology / Library | Role in Trimrr |
| :--- | :--- | :--- |
| **Backend Framework** | **Django 6.0** / Python 3.13 | Primary application framework, ORM, and redirect engine |
| **API Layer** | **Django REST Framework (DRF)** | JSON APIs for link CRUD, stats, and AI slug suggestions |
| **Primary Database** | **Neon PostgreSQL** | Serverless Postgres with pooled & unpooled connections |
| **Caching** | **Redis / Django Cache** | Fast redirect lookup caching and rate limiting |
| **Authentication** | **Django-Allauth** | Single-password email signup/login and OAuth SSO |
| **Payment Gateway** | **Razorpay SDK** | Pro/Enterprise checkout with HMAC webhook verification |
| **Frontend** | **Tailwind CSS + Alpine.js + Chart.js** | Responsive UI, interactive UTM builder, and live 7-day charts |
| **Deployment** | **Render + Gunicorn + WhiteNoise** | Production web service and static asset serving |

---

## 🌐 RESTful API Endpoints

| HTTP Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :---: |
| `GET / POST` | `/api/links/` | List user links or create a new short link | `X-API-Key` / Session |
| `GET / DELETE` | `/api/links/<short_code>/` | Retrieve or delete a specific short link | `X-API-Key` / Session |
| `GET` | `/api/links/<short_code>/stats/` | Fetch live click analytics for a link | `X-API-Key` / Session |
| `GET` | `/analytics/<short_code>/export/` | Download click logs as `csv` or `json` | Authenticated |
| `POST` | `/dashboard/links/<short_code>/check-health/` | Run an on-demand destination URL health check | Authenticated |
| `GET` | `/qr-image/?url=...` | Generate a PNG QR code for any valid URL | Public |
| `GET` | `/q/<short_code>/` | Tracked QR scan redirect | Public |
| `GET` | `/p/<slug>/` | Public link-in-bio landing page | Public |

---

## 🚀 Local Installation & Setup

```bash
# 1. Clone repository
git clone https://github.com/PranayaKD/trimrr.git
cd trimrr

# 2. Create virtual environment
python -m venv env
source env/bin/activate  # On Windows: .\env\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set up environment variables
cp .env.example .env
# Edit .env with your Neon PostgreSQL, Redis, and Razorpay keys

# 5. Run database migrations
python manage.py migrate

# 6. Run test suite
pytest

# 7. Start development server
python manage.py runserver
```

Open `http://127.0.0.1:8000` to access the application.

---

## 📄 Copyright & Author

Developed by **[PranayaKD](https://pranayakd.in/)** ([Pranaya Kumar Dash](https://github.com/PranayaKD)).  
Portfolio: **[https://pranayakd.in/](https://pranayakd.in/)**  

© 2026 Pranaya Kumar Dash. All rights reserved.

<div align="center">
  <sub>⭐ If you find Trimrr useful, please star the repository!</sub>
</div>
