<<<<<<< HEAD
# Stolen Vehicle Reporting and Verification Portal (SVRP)

A Django-based web application for stolen vehicle reporting, report management, and vehicle verification.

## Technology Stack
- Python
- Django 5.2
- MySQL
- HTML, CSS and JavaScript

## Main Modules
- **User:** Register vehicles, submit stolen vehicle reports, track report progress, and access available FIR documents.
- **Police Officer:** Review assigned reports, update investigation details, and verify vehicle records.
- **Administrator:** Manage users, police officers, police stations, reports, assignments, and system messages.

## Requirements
- Python 3.11 (or a compatible version)
- MySQL Server
- Git

## Setup Instructions (Windows)

1. Clone the repository:

   ```bash
   git clone https://github.com/saieshsai2003-prog/YOUR-REPOSITORY-NAME.git
   cd YOUR-REPOSITORY-NAME
   ```

2. Create and activate a virtual environment:

   ```bash
   py -m venv venv
   venv\\Scripts\\activate
   ```

3. Install dependencies:

   ```bash
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Create a MySQL database:

   ```sql
   CREATE DATABASE stolen_vehicle_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```

5. Copy `.env.example` to `.env` and enter your own database password, Django secret key, and any API/email credentials you use. Do not commit `.env`.

   Note: The project settings read environment variables. If you use a `.env` file, install and configure a dotenv loader, or set those variables in your terminal/IDE before running Django.

6. Apply database migrations:

   ```bash
   python manage.py migrate
   ```

7. Create an administrator account:

   ```bash
   python manage.py createsuperuser
   ```

8. Start the development server:
=======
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
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc

   ```bash
   python manage.py runserver
   ```

<<<<<<< HEAD
9. Open `http://127.0.0.1:8000/` in your browser.

## Important Notes
- The `media/` folder containing uploaded vehicle documents and user-submitted files is intentionally excluded from this repository. It is created by Django when files are uploaded.
- The local database and virtual environment are excluded. Each developer should create their own database and virtual environment.
- Police-station and jurisdiction data files required by the project are retained under `vehicles/data/` and the management commands.
- Configure API keys and email credentials using environment variables before using the related features.
- This repository is intended for academic and development use. Review Django's deployment security checklist before production deployment.
=======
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

>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
