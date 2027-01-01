# my-notes-backend

Django REST API for notes, with phone-OTP sign-in and JWT tokens.

## Run it

Requires Python 3.12 or newer.

    pip install -r requirements.txt
    copy .env.example .env        # then set a long random SECRET_KEY
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver

In development set `DEBUG=True`; the OTP is then printed in the console and returned
as `dev_otp`. Never do that on a real server.

## Test

    python manage.py test

## Layout

| Folder | Holds |
|---|---|
| `config/` | settings and the top-level URLs |
| `accounts/` | user model, signup, OTP, login, profile |
| `notes/` | notes CRUD, tags, stats |

## Endpoints

| Path | Methods |
|---|---|
| `/api/auth/signup/`, `login/`, `verify-otp/`, `resend-otp/` | POST |
| `/api/auth/token/refresh/`, `logout/` | POST |
| `/api/auth/me/` | GET, PATCH |
| `/api/notes/` | GET, POST |
| `/api/notes/<id>/` | GET, PUT, PATCH, DELETE |
| `/api/tags/` | GET, POST |

## Examples

Bodies and responses are JSON. Tokens are shortened and timestamps are samples.

Every response has the same shape, and the HTTP status code says how it went:

    {"status": "success", "data": {...}}
    {"status": "error", "data": {"message": "Text to show the user", "errors": {}}}
    {"status": "error", "data": {"message": "Please correct the errors below.",
                                 "errors": {"phone": ["Message about one field"]}}}

The examples below show the contents of `data` only.

### Sign up (new user)

    POST /api/auth/signup/
    {"name": "Asha", "email": "asha@example.com", "phone": "+919876543210"}

    201 {"message": "OTP sent to +919876543210", "destination": "+919876543210", "dev_otp": "036605"}
    400 {"message": "Please correct the errors below.",
         "errors": {"email": ["An account with this email already exists. Please log in."],
                    "phone": ["An account with this phone number already exists. Please log in."]}}

`dev_otp` is only present when `DEBUG=True`.

### Log in (existing user)

    POST /api/auth/login/
    {"phone": "+919876543210"}

    200 {"message": "OTP sent to +919876543210", "destination": "+919876543210", "dev_otp": "079719"}
    404 {"message": "No account found for this phone number. Please sign up.", "errors": {}}

### Verify the OTP (finishes signup or login)

    POST /api/auth/verify-otp/
    {"destination": "+919876543210", "code": "036605"}

    200 {"user": {"id": 1, "name": "Asha", "email": "asha@example.com", "phone": "+919876543210"},
         "access": "eyJ...", "refresh": "eyJ..."}
    400 {"message": "Invalid OTP. Please try again.", "errors": {}}

`resend-otp/` takes `{"destination": "+919876543210"}`. `token/refresh/` and `logout/` take
`{"refresh": "eyJ..."}`. Too many requests get a `429`.

### Notes

Send the access token on every request below, and on `/api/auth/me/`:

    Authorization: Bearer eyJ...

Create a note (at least one of `title`, `content` or `url` is required). `tags` is a list of ids of your own
tags; create tags first. Notes are returned with the full tags:

    POST /api/notes/
    {"title": "Django", "content": "Learn models", "tags": [1, 2]}

    201 {"id": 1, "title": "Django", "content": "Learn models",
         "tags": [{"id": 1, "name": "python", "created_at": "2026-12-26T08:20:00Z"},
                  {"id": 2, "name": "web", "created_at": "2026-12-26T08:20:00Z"}], "url": "",
         "created_at": "2026-12-26T08:24:49.575739Z", "updated_at": "2026-12-26T08:24:49.575757Z"}

List notes, 20 per page. Optional filters: `?search=`, `?tag=`, `?url=`, `?page=`.
`tag` takes tag ids from `/api/tags/`; separate several with commas to match any of them.

    GET /api/notes/?tag=1,2

    200 {"filters": {"search": null, "tag": [1, 2], "url": null, "ordering": null},
         "stats": {"notes": 3, "this_week": 2, "tags": [{"id": 1, "name": "python", "count": 1}]},
         "count": 1, "previous": null, "next": null, "results": [ {"id": 1, "title": "Django", ...} ]}

`filters` shows what was applied (`null` or `[]` when not set). `count` is how many notes match them.
`stats` is always about all your notes: `notes` (total), `this_week` (added in the last 7 days) and
`tags` (each of your tags with the number of notes using it).

Create a tag (the name is stored in lowercase, without a leading `#`):

    POST /api/tags/
    {"name": "Python"}

    201 {"id": 1, "name": "python", "count": 0}

Tags. `/api/tags/?search=lead` lists only tags whose name contains that text:

    GET /api/tags/     200 {"filters": {"search": null}, "count": 2, "previous": null, "next": null,
                              "results": [{"id": 1, "name": "python", "count": 1}, {"id": 2, "name": "web", "count": 1}]}

## Before going live

- Send OTPs through a real SMS provider (see `accounts/otp.py`).
- Set `CORS_ALLOWED_ORIGINS` in `.env` to your website, and `ALLOWED_HOSTS` to your domain.
- Turn on HTTPS settings (`python manage.py check --deploy`).
- Use a shared cache for rate limits if you run more than one process.
