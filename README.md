# Digitaldreamer_Admin Public Website

A responsive Phase 1 public website for Digitaldreamer_Admin, built with HTML5, CSS3 and vanilla JavaScript.

## Existing public features

- Responsive corporate navigation
- Home, About, IT Solutions, AI and Automation, Training and SIWES, Certifications, Projects, Products and Contact sections
- Cloud, DevOps, software development, AI and IT support service cards
- Technology training and SIWES highlights
- Microsoft, GitHub, Kubernetes and DevOps certification preparation
- Project and capability showcase
- Product category filtering and text search
- Product and general enquiry links to WhatsApp
- Browser-side form validation
- A generated enquiry reference included in the WhatsApp message
- Responsive layouts and image fallback styling

## WhatsApp configuration

Open `script.js` and update the `BUSINESS` object:

```js
const BUSINESS = {
  whatsapp: "2349073073873",
  email: "",
  phoneDisplay: "09073073873",
  location: "Campus / office address to be confirmed"
};
```

The configured WhatsApp number is `09073073873`. The WhatsApp link uses international format `2349073073873`.

## Run locally

Python's built-in server is sufficient:

```bash
python3 -m http.server 4173 --bind 127.0.0.1
```

Open `http://127.0.0.1:4173`.

## Customer and student portals

The customer and student portals use the Django REST API and existing account
system. Start both servers, then open the sign-in page:

- Sign in / registration: `http://127.0.0.1:4173/login.html`
- Customer portal: `http://127.0.0.1:4173/customer-portal.html`
- Student portal: `http://127.0.0.1:4173/student-portal.html`
- Backend health: `http://127.0.0.1:8000/api/v1/health/`

Portal pages require a signed-in account of the matching role. Customers can
manage their profile, submit and track their own enquiries, and view requests
whose status has been updated to quoted, accepted or declined. Students can
manage their profile, submit and track SIWES applications and placements, browse
published training programmes and courses, request enrolment, and view their
own approved course materials, schedules, attendance and recorded lesson
progress. Course, enrolment, schedule, attendance and placement areas show
empty states until real records are entered by authorized administrators or
assigned staff. Certification progress and practice exam history are not
implemented. No sample quotations, training records or certification results
are generated.

The frontend uses Django session authentication with CSRF protection. It sends
requests with browser-managed session credentials and obtains CSRF tokens from
the API; it does not store passwords or session credentials in local storage.
Backend role checks and owner-scoped querysets enforce access independently of
the frontend.

Run the frontend from the project root:

```bash
python3 -m http.server 4173 --bind 127.0.0.1
```

Run the backend in another terminal:

```bash
cd backend
export DJANGO_ENV_FILE="$HOME/.config/digitaldreamerinfotech/backend.env"
source .venv/bin/activate
python manage.py runserver 127.0.0.1:8000
```

To test authentication, portal permissions and training/SIWES workflows:

```bash
cd backend
export DJANGO_ENV_FILE="$HOME/.config/digitaldreamerinfotech/backend.env"
source .venv/bin/activate
python manage.py test apps.accounts apps.training
```

For detailed API routes, database setup and known limitations, see
[`backend/README.md`](backend/README.md).

## Phase 1 boundaries

The public website remains static. Its WhatsApp contact flow does not create a
database enquiry; portal customer enquiries are persisted through the backend.
Product catalogue items are not stock-verified until real products, prices and
inventory are supplied.

## Launch checklist

- Add the official email and office address
- Have an authorized administrator publish real programmes/courses and create
  course schedules, assignments, SIWES placements and attendance records
- Confirm training details, SIWES arrangements, prices and course availability
- Replace or supplement stock Unsplash imagery with approved business images
- Add only genuine projects and testimonials
- Configure secure HTTPS hosting and production CORS/CSRF trusted origins
- Implement certification-progress tracking before showing learner certification records

## Backend foundation

A Django backend with account authentication and customer/student portal APIs is
available in [`backend/`](backend/README.md). It uses PostgreSQL configuration
and a custom user model. Read the backend README for environment setup,
permissions, API details and PostgreSQL requirements. See
[`ARCHITECTURE.md`](ARCHITECTURE.md) for the current implementation boundaries
and future platform roadmap.
