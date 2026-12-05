# Stolen Vehicle Reporting & Verification Portal (SVRP)

A Django-based web application for reporting and verifying stolen vehicles. The project includes separate user/officer/admin workflows and vehicle/report management features.

## Features in the source code

- User registration, login, and profile management
- Vehicle registration and vehicle information management
- Stolen-vehicle report submission with supporting uploads
- Vehicle search and verification
- User, officer, and administrator dashboards
- Report review and status management
- Notifications and report messaging
- Contact messaging

## Technology stack

- Python
- Django 5.2
- MySQL
- HTML, CSS, JavaScript
- Pillow for image handling
- ReportLab for PDF generation


  - ## Screenshots

### Login Page
![Login Page](images/login.png)

### User Dashboard
![User Dashboard](images/user-dashboard.png)

### Officer Dashboard
![Officer Dashboard](images/officer-dashboard.png)

### Vehicle Report Details
![Report Details](images/report-details.png)

### Report Stolen Vehicle
![Report Vehicle](images/report-vehicle.png)


## Project structure

```text
config/       Django project settings and URL configuration
vehicles/     Main Django application
  migrations/ Database migrations
  templates/  HTML templates
  static/     CSS, JavaScript, and static images
manage.py     Django management utility
requirements.txt
```

## Local setup

1. Install Python and MySQL.
2. Create a MySQL database (default name: `stolen_vehicle_db`).
3. Create and activate a virtual environment.
4. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

5. Set the environment variables before running the project:

   - `DJANGO_SECRET_KEY` — a new, private Django secret key
   - `DJANGO_DEBUG` — `True` for local development; `False` for production
   - `DJANGO_ALLOWED_HOSTS` — comma-separated host names
   - `MYSQL_DATABASE`
   - `MYSQL_USER`
   - `MYSQL_PASSWORD`
   - `MYSQL_HOST`
   - `MYSQL_PORT`
   - `GOOGLE_GEOCODING_API_KEY` — only if using the geocoding integration
   - `SVRP_EMAIL` and `SVRP_EMAIL_PASSWORD` — only if email sending is configured

6. Apply migrations and create an admin account:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

7. Start the development server:

   ```bash
   python manage.py runserver
   ```

Open `http://127.0.0.1:8000/` in your browser.

## Security and data note

This repository intentionally excludes local databases, virtual environments, uploaded media, and private configuration. Do not commit real user records, vehicle documents, passwords, API keys, or secret keys. Configure secrets through environment variables.

## Project status

This repository contains the project source code. Deployment and production readiness should be assessed separately; do not use Django's development server for public production hosting.

## 👨‍💻 Author

**Saiesh M**

MCA Student | Python & Django Developer

- GitHub: https://github.com/saieshsai2003-prog
- LinkedIn: https://linkedin.com/in/saiesh-m-156bb1351
- Email: saieshsai2003@gmail.com

