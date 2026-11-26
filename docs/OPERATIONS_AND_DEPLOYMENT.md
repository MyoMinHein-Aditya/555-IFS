# Operations, Integrations, Security & Deployment Guide

## 1. Environment Variables
See `.env.example` for the full list of variables:
- **Core:** `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`False` in production), `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `STORE_BASE_URL`, `TIME_ZONE=Asia/Yangon`.
- **Database:** Leave `DB_ENGINE` blank for SQLite dev, or set `DB_ENGINE=postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` for production PostgreSQL.
- **Viber Bot:** `VIBER_ENABLED`, `VIBER_BOT_TOKEN`, `VIBER_MANAGER_USER_ID`, `VIBER_WEBHOOK_SECRET`, `VIBER_SENDER_NAME`.
- **Ninja Van Myanmar:** `NINJAVAN_MODE` (`MANUAL` or `API`), `NINJAVAN_BASE_URL`, `NINJAVAN_CLIENT_ID`, `NINJAVAN_CLIENT_SECRET`, `NINJAVAN_WEBHOOK_SECRET`.
- **Email:** `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.

---

## 2. Viber Integration Guide
1. When an order is placed, `notifications.services.send_viber_manager_notification()` formats the complete order summary and attempts delivery via Viber Bot API (`chatapi.viber.com/pa/send_message`).
2. **Important:** If Viber credentials are missing or the Viber API is unreachable, checkout **never fails**. The failure is recorded in `NotificationLog` with exponential retry backoff and surfaced in the Manager Dashboard (`Viber & Audit Logs` tab).
3. To enable live Viber Bot notifications, register a Viber Bot account, obtain `VIBER_BOT_TOKEN`, have the shop manager subscribe/message the bot to obtain their `VIBER_MANAGER_USER_ID`, and set `VIBER_ENABLED=True` in `.env`.

---

## 3. Ninja Van Myanmar Integration Guide
- **Manual Mode (Default & Immediate Production Ready):** Set `NINJAVAN_MODE=MANUAL`. In `/manager/`, open any `CONFIRMED` / `PACKED` order, enter the Ninja Van Tracking ID, parcel weight, and delivery cost, and click **Save Ninja Van Shipment & Mark Shipped**.
- **API Mode:** When Ninja Van Myanmar production OAuth credentials (`NINJAVAN_CLIENT_ID`, `NINJAVAN_CLIENT_SECRET`, `NINJAVAN_WEBHOOK_SECRET`) are approved, set `NINJAVAN_MODE=API` in `.env` or Manager Settings. Point Ninja Van webhooks to `https://<your-domain>/api/v1/webhooks/ninjavan`.

---

## 4. Shop Manager Daily Guide
1. Open `/manager/` on mobile or desktop and sign in.
2. Upload the store's **KBZPay QR Image** and set KBZPay account details under **KBZPay & Settings**.
3. Check the **Payment Verification** tab for customer-submitted KBZPay references & screenshots.
4. **Always confirm actual receipt in your KBZPay app/account** before clicking **Verify & Mark PAID**.
5. Transition confirmed orders through **Processing -> Packed -> Shipped** by entering the Ninja Van Tracking ID.

---

## 5. Production Deployment & Backup Checklist
- Set `DJANGO_DEBUG=False` and generate a 50+ char random `DJANGO_SECRET_KEY`.
- Use PostgreSQL (`DB_ENGINE=postgresql`) with daily automated `pg_dump` backups and restore drills.
- Run `python manage.py collectstatic` and serve behind Nginx/Caddy + Gunicorn/Uvicorn with HTTPS.
- Schedule cron tasks every 5–15 minutes:
  - `python manage.py expire_reservations`
  - `python manage.py retry_notifications`
- Run `python manage.py check --deploy` before going live.
