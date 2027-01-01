# SpendSense AI – Multi-User (Email & Password)

A Flask + SQLite smart expense tracker with separate private accounts.

## Features
- Email and password registration/login (passwords are securely hashed)
- Separate transactions, budgets, custom categories and savings goals for each user
- Login-protected dashboard and API endpoints
- Logout
- Responsive dashboard, charts, CSV export, language options, voice input and scheme information

## Run on Windows
1. Install Python 3.11 or newer and ensure the `py` command works.
2. Extract this ZIP.
3. Double-click `run.bat`.
4. Open `http://127.0.0.1:5000` in Chrome.
5. Create an account with your name, email and a password (at least 8 characters).

Keep the command window open while using the website. To stop the server, press `Ctrl+C` in that window.

## Fresh database
The previous single-user records were intentionally removed when multi-user authentication was added. A fresh database is created automatically. Each new account receives its own data space.

## Deployment notes
Set a strong `FLASK_SECRET_KEY` environment variable in production. Use HTTPS. For persistent hosted data, configure durable storage or migrate SQLite to a managed database; ephemeral hosting storage may be reset during redeploys. Do not expose this demo publicly without reviewing production security and database persistence.

## Google Login
Google Login is intentionally not included. This version uses Email + Password only; no Google OAuth credentials are needed.
