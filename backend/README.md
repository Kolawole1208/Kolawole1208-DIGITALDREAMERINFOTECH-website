# Digitaldreamer_Admin Backend

Django REST API foundation for the existing Phase 1 website. The frontend remains at the repository root and is served separately.

## Project structure

```text
backend/
├── .env.example
├── apps/
│   ├── accounts/
│   │   ├── migrations/
│   │   ├── admin.py
│   │   ├── models.py
│   │   ├── permissions.py
│   │   ├── serializers.py
│   │   ├── staff_views.py
│   │   ├── test_api.py
│   │   ├── test_staff_portal.py
│   │   ├── tests.py
│   │   └── views.py
│   └── training/
│       ├── migrations/
│       ├── admin.py
│       ├── models.py
│       ├── permissions.py
│       ├── serializers.py
│       ├── services.py
│       ├── tests.py
│       └── views.py
├── config/
│   ├── api_urls.py
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── manage.py
└── requirements.txt
```

`.venv/` is the local Python environment and is ignored by Git.

## Stack and setup

- Python 3.12
- Django 6.1
- Django REST Framework
- PostgreSQL 16
- `django-cors-headers`, `psycopg[binary]`, and `python-dotenv`

The dependencies are pinned in `requirements.txt`. Activate the existing virtual environment from this directory:

```bash
source .venv/bin/activate
```

If creating a fresh environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Local PostgreSQL

PostgreSQL 16 was installed in the Ubuntu 24.04 WSL environment and the local service was started. A local database named `digitaldreamerinfotech` and a matching Linux login role were created. That role owns only this development database and has `CREATEDB` for Django's temporary test databases; it is not a PostgreSQL superuser.

The local database uses Unix-socket peer authentication. No database password is stored. To check the service and connection:

```bash
pg_isready -h 127.0.0.1 -p 5432
psql -d digitaldreamerinfotech -c 'SELECT current_database(), current_user;'
```

These are local development settings. Do not configure this project to connect to a production database.

## Environment and secret handling

Copy `.env.example` to `.env` and set a private `DJANGO_SECRET_KEY` and local PostgreSQL connection details. Django uses `DJANGO_ENV_FILE` when set; otherwise it looks for `backend/.env`.

This checkout lives on `/mnt/c`, where Linux file permissions may not protect secrets. The current development configuration is stored outside the repository at:

```text
$HOME/.config/digitaldreamerinfotech/backend.env
```

It was created with mode `0600`. The file contains a generated local-only Django key and the peer-authenticated database configuration. It is not in Git or the project tree. To start the server, export its path as shown below. Never copy the actual key into source control, chat or a frontend file.

For a new WSL user, create a private config file on the Linux filesystem, set permissions to `600`, and set `DJANGO_ENV_FILE` to that file. Production must set a non-placeholder secret, database password, explicit hosts, HTTPS CORS origins, and HTTPS CSRF trusted origins.

## Current database schema and migrations

`AUTH_USER_MODEL = "accounts.User"` was configured before the first migration. The custom user extends Django's `AbstractUser`, uses Django password hashing, and supports Administrator, Customer, Student, Instructor and Staff role values. Emails are unique. Public registration permits only Customer and Student roles; the Django superuser creation command assigns Administrator role.

The following migrations have been applied to the local PostgreSQL database:

- `accounts.0001_initial`: custom user
- `accounts.0002_...`: customer/student profiles, quotations and SIWES applications
- `accounts.0003_...`: unique email and administrator-aware user manager
- `accounts.0004_...`: longer random public references
- `accounts.0005_...`: case-insensitive unique email addresses
- `accounts.0006_...`: SIWES placement, progress and review fields
- `training.0001_initial`: programmes, courses, enrolments and learning records

No sample customer, student, quotation or application records were created. Django's built-in tables (auth, admin, sessions and content types) are also migrated.
Migration `0005` replaces the case-sensitive email constraint with a unique
index on lowercase email values. Existing email addresses were checked for
case-insensitive duplicates before applying it; the migration preserves rows.
Phase 2C's `accounts.0006` and `training.0001` migrations were applied to the
local database after reviewing the additive migration plan. They add SIWES
placement/progress fields and training tables without resetting or deleting
existing data. On another development database, review the plan and run
`python manage.py migrate`.

When models change, use:

```bash
python manage.py makemigrations
python manage.py migrate
```

Review the generated migration before applying it.

## API endpoints

All endpoints are under `/api/v1/`. Session authentication is used, and protected writes require CSRF protection.

### Authentication and account management

The primary account API is under `/api/v1/auth/`. Authentication uses Django
sessions, not bearer tokens. This is appropriate for the browser-based frontend:
the configured local origins use credentials-enabled CORS and CSRF protection.
The frontend must use `credentials: "include"` for requests and keep the CSRF
token in memory; do not put session credentials in local storage.

- `GET /auth/csrf/` — set the CSRF cookie and return `{"csrfToken":"..."}`
- `POST /auth/register/` — register a Customer or Student; role defaults to
  Customer. Public registration cannot create Administrator, Instructor or
  Staff accounts.
- `POST /auth/login/` — sign in using `email` and `password`; the legacy
  `username` field is also accepted. Email matching is case-insensitive. The
  response includes a refreshed `csrfToken` because Django rotates the CSRF
  token during login.
- `POST /auth/logout/` — end the signed-in session; requires authentication
  and CSRF.
- `GET /auth/me/` — return only the signed-in user's safe account summary.
- `PATCH /auth/me/` — update only `email`, `first_name` and `last_name`.
  Role, username and permission fields cannot be changed here.
- `POST /auth/change-password/` — require the current password and matching,
  policy-compliant new password fields.

All paths above are prefixed with `/api/v1`. Registration returns `201` and a
safe user summary; invalid registration returns `400`. Login returns `200` and
the user summary, or a generic `401` for invalid credentials or inactive
accounts. Throttled requests return `429`. Authenticated write requests require
the CSRF token and session cookie.

Example registration request (replace the sample values before use):

```json
{
  "username": "sample-customer",
  "email": "customer@example.test",
  "password": "<your-private-password>",
  "first_name": "Sample",
  "last_name": "Customer",
  "role": "customer"
}
```

For browser login, first call `/api/v1/auth/csrf/` with credentials included,
then send its `csrfToken` as the `X-CSRFToken` header on the login POST. Replace
the in-memory CSRF token with the refreshed `csrfToken` returned by login.
Include credentials and that refreshed token on subsequent `/me/`,
password-change and logout requests. A minimal browser flow is:

```js
const api = "http://127.0.0.1:8000/api/v1";
const csrfResponse = await fetch(`${api}/auth/csrf/`, {
  credentials: "include"
});
let { csrfToken } = await csrfResponse.json();

const loginResponse = await fetch(`${api}/auth/login/`, {
  method: "POST",
  credentials: "include",
  headers: {
    "Content-Type": "application/json",
    "X-CSRFToken": csrfToken
  },
  body: JSON.stringify({
    email: "customer@example.test",
    password: "<your-private-password>"
  })
});
const loginResult = await loginResponse.json();
if (!loginResponse.ok) throw new Error(loginResult.detail);
csrfToken = loginResult.csrfToken;
```

Keep the session cookie in the browser-managed cookie jar and the CSRF token
in memory; do not put authentication material in local storage. The existing
`/api/v1/accounts/...` URLs remain available for compatibility; new
integrations should use `/api/v1/auth/...`.

Password reset is not exposed yet. The project has no configured and tested
email delivery, so it does not pretend to send reset messages or issue
unrequested reset tokens. Configure and verify a mail provider before adding
the request/confirm reset flow.

### Roles and access

- **Administrator:** account and role management is restricted to Django
  superusers and active Django staff users with the Administrator role.
  Public registration cannot assign this role.
- **Customer:** may register publicly and access their own account and
  customer-linked records.
- **Student:** may register publicly and access only their own profile,
  training enrolments, learning records, and SIWES applications/placements.
- **Instructor / Staff:** accounts are created by an authorized administrator.
  Their base role does not grant student, customer, or administrator access.
  Training attendance/progress and SIWES placement access is limited to
  explicitly assigned courses or placements. Staff operational APIs also
  require their corresponding Django model permissions.

Role checks and ownership checks are enforced by the backend, not by frontend
visibility. The API does not expose password hashes, Django permission fields,
or other users' profile data.

### Django admin user management

Authorized administrators can search accounts by username, name and email,
filter by role and active status, create accounts, assign platform roles, and
activate or deactivate users. The user admin does not offer account deletion;
deactivation preserves related records. Only accounts with the Administrator
role are made Django staff by this interface. The `is_superuser` flag is never
editable there, and ordinary Staff-role users cannot manage accounts. The
existing `Breath` superuser account is preserved.

To reset a user's password interactively from the backend directory:

```bash
export DJANGO_ENV_FILE="$HOME/.config/digitaldreamerinfotech/backend.env"
.venv/bin/python manage.py changepassword USERNAME
```

Replace `USERNAME` with the account's username. Authorized administrators can
also use Django admin's supported change-password action.

### Customer and student portal

- `GET/PATCH /portal/customer/profile/` and
  `GET/PATCH /portal/student/profile/` — view or update the signed-in user's
  name/email and role-specific profile. Each route requires its matching role.
- `GET /portal/customer/dashboard/` — account status, counts and recent
  customer-owned enquiry activity.
- `GET/POST /portal/customer/enquiries/` — list only the customer's enquiries
  or submit a new enquiry. Enquiries reuse the existing `QuotationRequest`
  model; the selected service is its subject and `requirements` stores the
  message.
- `GET /portal/customer/quotations/` — show only that customer's requests in
  quoted, accepted or declined status. The existing model has no formal quote
  pricing or attachment fields, so the portal does not invent them.
- `GET /portal/student/dashboard/` — account status and the student's own SIWES
  summary.
- `GET /portal/student/training/` — compatibility summary based on the
  student's real course enrolments.
- `GET /portal/student/certification-preparation/` — preparation summary;
  practice exam and certification-progress records are not implemented.
- `GET/POST /portal/siwes-applications/` — students can submit and view only
  their own SIWES applications. Trusted administrators can list applications.
- `PATCH /portal/siwes-applications/<reference>/` — a student can update and
  resubmit only their own application when it is awaiting information or
  submitted.
- `PATCH /portal/siwes-applications/<reference>/status/` — authorised administrators can update an application status.
- `GET/POST /portal/siwes-placements/` and
  `GET /portal/siwes-placements/<id>/` — administrators assign placements;
  students and supervisors can view only their own or assigned placements.
- `POST /portal/siwes-placements/<id>/updates/` — the assigned supervisor
  records progress updates; students see only updates marked visible.

SIWES fields include institution, department, course, duration, dates,
placement details, assigned supervisors and visible progress updates. Customer,
student, instructor/staff and administrator access is scoped server-side.

### Training, enrolment and SIWES placement workflows

The `training` app provides real programme, course, module, lesson, enrolment,
schedule, attendance and lesson-progress records. The Django admin manages
programmes/courses, content, assignments, schedules, enrolments and attendance.
New records are not seeded automatically; students see empty states until an
administrator publishes real programmes and courses.

- `GET /training/programmes/`, `GET /training/courses/` — students browse only
  published, active training offerings.
- `GET/POST /training/enrolments/` — list the student's own enrolments or
  request a course place. Duplicate requests, closed registration windows and
  capacity limits are rejected.
- `GET /training/my-courses/` — approved, active and completed enrolments.
- `GET /training/courses/<slug>/content/` — course materials for an approved,
  active or completed student enrolment (or explicitly assigned course staff).
- `GET /training/schedules/`, `GET /training/attendance/` — personal schedule
  and attendance records only.
- `GET /training/progress/`, `GET /training/lesson-progress/` — recorded
  learning progress for courses the student is allowed to access.
- `PUT /training/lessons/<id>/progress/` — a student marks a lesson in their
  own approved/active course as complete.
- `GET /training/lessons/documents/<file>` — private course PDF download;
  access is authenticated and ownership/assignment checked.

#### Instructor portal

Open `http://127.0.0.1:4173/instructor-portal.html` with an active Instructor
account. An administrator must assign the account to a course through Django
admin before the instructor can see its students or content.

- `GET /training/instructor/dashboard/` — assignment-scoped course summaries,
  upcoming sessions, actual recent activity and attendance follow-up.
- `GET /training/instructor/students/` and
  `GET /training/instructor/schedules/` — students with access-eligible
  enrolments and schedules belonging only to assigned courses.
- `GET/POST /training/instructor/courses/<id>/modules/` and
  `GET/PATCH /training/instructor/modules/<id>/` — manage modules only in
  assigned courses.
- `GET/POST /training/instructor/modules/<id>/lessons/` and
  `GET/PATCH /training/instructor/lessons/<id>/` — manage lesson content;
  document uploads are validated private PDFs.
- `GET /training/instructor/attendance/<schedule_id>/` — view records for an
  assigned course. `POST` to the same route requires
  `CourseAssignment.can_manage_attendance`.
- `GET/POST /training/instructor/progress/` — view actual lesson progress;
  updates require `CourseAssignment.can_manage_progress`.

The instructor portal also uses the existing `/auth/me/`,
`/auth/change-password/`, and `/auth/logout/` endpoints for profile, password
and session management. Course completion remains an administrative decision
and is permitted only after real lesson-completion records exist.

#### Staff portal and permissions

Open `http://127.0.0.1:4173/staff-portal.html` with an active Staff account.
The dashboard returns only summary data for permissions assigned to that user.
Create Staff accounts through Django admin and grant only the needed model
permissions, either directly or through a Django group. The user admin exposes
groups and user permissions without exposing the superuser flag.

Staff API paths use the `/api/v1/staff/` prefix:

- `GET /dashboard/` and `GET /reports/` — permission-scoped counts, activity
  and aggregate operational reports.
- `GET /students/`, `GET /courses/`, `GET /supervisors/` — student profile,
  course and supervisor lists, each requiring the matching view permission.
- `GET /enrolments/` requires `training.view_enrolment`; `PATCH
  /enrolments/<id>/status/` requires both view and
  `training.change_enrolment`. Workflow transitions and capacity checks are
  enforced by the existing training service.
- `GET /siwes/applications/` requires `accounts.view_siwesapplication`;
  `PATCH /siwes/applications/<reference>/status/` also requires
  `accounts.review_siwes_applications` and uses the existing SIWES transition
  service.
- `GET/POST /siwes/placements/` requires
  `accounts.view_siwesplacement` / `accounts.add_siwesplacement`.
  `GET/PATCH /siwes/placements/<id>/` requires view, and updates also require
  `accounts.change_siwesplacement`.
- `GET/POST /schedules/` requires `training.view_trainingschedule` /
  `training.add_trainingschedule`; `GET/PATCH /schedules/<id>/` requires view,
  with `training.change_trainingschedule` additionally required for updates.
- `training.view_attendancerecord` enables attendance summary/report access.

Relevant permission codenames are Django-generated model permissions for
`accounts.User`, `accounts.SIWESApplication`, `accounts.SIWESPlacement`,
`training.Course`, `training.Enrolment`, `training.TrainingSchedule` and
`training.AttendanceRecord`, plus the custom `accounts.review_siwes_applications`
permission. Assign only the capabilities needed for the staff member's work.
Staff-role accounts do not gain Django admin or platform-administrator rights.
All protected writes continue to use session authentication and CSRF.

No example training or SIWES records are created.

### Quotations

- `POST /quotations/` — public or signed-in requester creates a quotation request and receives a persistent reference and acknowledgement response.
- `GET /quotations/` — authenticated customer sees only their own requests; authorised administrators can see all.
- `GET /quotations/<reference>/` — requester can retrieve only their own quotation; administrators can retrieve any.
- `PATCH /quotations/<reference>/status/` — authorised administrators update status.

Public quotations are saved in PostgreSQL. Anonymous submissions are not attached to an account, and there is no email notification yet. Admin review can be done in Django admin or the protected status endpoint.

### Permissions and request limits

Public registration, login and quotation submission have scoped throttles.
General API requests also have anonymous/user rate limits. Role labels alone do
not grant administrator privileges: management endpoints require a Django
superuser or an `is_staff` account with the Administrator role. Object-level
data access is scoped to the signed-in owner.

## Start the server

From the repository root:

```bash
cd backend
export DJANGO_ENV_FILE="$HOME/.config/digitaldreamerinfotech/backend.env"
source .venv/bin/activate
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

Health endpoint: `http://127.0.0.1:8000/api/v1/health/`.

To open the Django admin, visit:

```bash
http://127.0.0.1:8000/admin/
```

The existing local `Breath` superuser account is preserved. If creating a
separate superuser is explicitly needed, use `python manage.py createsuperuser`;
do not create duplicate administrators unnecessarily.

The frontend can be served separately from the project root on port 4173.

## Tests

Run the backend tests against Django's temporary PostgreSQL test database:

```bash
cd backend
export DJANGO_ENV_FILE="$HOME/.config/digitaldreamerinfotech/backend.env"
source .venv/bin/activate
python manage.py test apps.accounts apps.training
```

Tests cover password hashing, public registration restrictions, duplicate
case-insensitive emails, email/username login, CSRF, inactive accounts, logout,
current-user profile updates, password changes, user-admin permissions,
customer/student portal role boundaries, owner-scoped enquiry/quotation/SIWES
data, enrolment ownership, capacity and duplicate checks, published training
visibility, course-content authorization, attendance/progress ownership,
SIWES placement transitions, PDF validation, instructor assignment scoping,
instructor material/attendance/progress permissions, staff model-permission
boundaries, staff enrolment/SIWES workflows and schedule/placement operations.

## Remaining limitations

Certification-progress tracking and practice exams, profile-image uploads,
products, inventory, orders, payments, email notifications/password reset,
audit logs, production monitoring and deployment are not implemented. The
instructor and staff portals display empty states until real training, schedule,
attendance, SIWES and enrolment records exist and the relevant accounts receive
their assignments or permissions. No payment processing, fake dashboard data
or fake email delivery is present. Production still requires real HTTPS
origins, secure secret/database configuration, and a configured email provider
before password reset is implemented.
