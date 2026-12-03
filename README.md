# Trimrr — URL Shortener, QR & Analytics Platform

[![Live Demo](https://img.shields.io/badge/Live-trimrr--3e02.onrender.com-4F46E5?style=for-the-badge)](https://trimrr-3e02.onrender.com/)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.0-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://neon.tech/)

**Shorten links. Track every click.**  
Trimrr is a full-stack link management platform built with Django, Neon PostgreSQL, Tailwind CSS, and Alpine.js.

---

## Launch Video

https://github.com/PranayaKD/trimrr/raw/main/assets/trimrr-launch.mp4

*(16:9 launch video rendered with Hyperframes — [watch/download](assets/trimrr-launch.mp4))*

---

## Key Features

- **Unlimited Guest Links**: Shorten URLs directly from the home page without signing up.
- **Tracked QR Codes**: Generate instant PNG QR codes and track scans via `/q/<code>/`.
- **Link-in-Bio Pages**: Publish clean `/p/<slug>/` landing pages for your bio links.
- **Campaigns & UTM Builder**: Attach `utm_source`, `utm_medium`, and `utm_campaign` tags before shortening.
- **Real-Time Analytics & Export**: Inspect country, city, device, browser, and referrer data, and export click logs as **CSV** or **JSON**.
- **Link Health Checker**: On-demand and scheduled (`check_link_health`) checks to flag broken (`4xx`/`5xx`) destination URLs.
- **Branded Links, Teams & REST API**: Role-based workspaces, `X-API-Key` authentication, and Razorpay billing integration.

---

## Tech Stack

- **Backend**: Python 3.13, Django 6, Django REST Framework, django-allauth
- **Database & Cache**: Neon PostgreSQL, Redis
- **Frontend**: Django Templates, Tailwind CSS, Alpine.js, Chart.js
- **Deployment**: Render (`gunicorn`), WhiteNoise

---

## Local Setup

```bash
git clone https://github.com/PranayaKD/trimrr.git
cd trimrr
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

Run tests:

```bash
pytest
```
