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

   ```bash
   python manage.py runserver
   ```

9. Open `http://127.0.0.1:8000/` in your browser.

## Important Notes
- The `media/` folder containing uploaded vehicle documents and user-submitted files is intentionally excluded from this repository. It is created by Django when files are uploaded.
- The local database and virtual environment are excluded. Each developer should create their own database and virtual environment.
- Police-station and jurisdiction data files required by the project are retained under `vehicles/data/` and the management commands.
- Configure API keys and email credentials using environment variables before using the related features.
- This repository is intended for academic and development use. Review Django's deployment security checklist before production deployment.
