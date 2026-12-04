# DIGITALDREAMERINFOTECH Public Website

A responsive public website for DIGITALDREAMERINFOTECH, a Technology and Digital
Solutions Company. The site is built with HTML5, CSS3 and vanilla JavaScript.

**Empowering People. Enabling Businesses. Building the Future.**

Alongside technology services, practical technology education and skills
development are a second core activity.

## Existing public features

- Responsive corporate navigation
- Home, About Us, Our Story & Impact, Technology Capabilities, How We Work, Capabilities in Practice, Training, Products, FAQ and Contact sections
- Company introduction, mission, vision and six core values
- Organization history and verified training milestones
- A four-stage process covering discovery, planning, implementation, review and support
- Seven capability cards for web design, software development, Azure/cloud computing, DevOps/CI/CD, Kubernetes/containerisation, cybersecurity/DevSecOps and AI/automation
- Technology capability showcase without unverified client or project claims
- Practical technology education and skills development as a second core activity, including information about future training, SIWES and certification preparation
- Product category filtering and text search
- Product and general enquiry links to WhatsApp
- Contact form with required-field validation and optional contact details
- Category- and reference-bearing WhatsApp enquiry messages for visitors to review and send (no website-server submission)
- Keyboard-accessible FAQ disclosures
- Responsive layouts and image fallback styling
- Open Graph and search metadata
- Owner-provided logo in the site header and footer, with a symbol-derived SVG favicon

Training programmes and learning opportunities will be announced as they
become available. Enrolment is not currently open, and the organisation does
not currently have an established physical training centre. Product listings
are enquiry-based and do not indicate confirmed stock.

## WhatsApp configuration

Open `script.js` to configure the existing business contact details:

```js
const BUSINESS = {
  whatsapp: "2349073073873",
  email: "digitaldreamer.services@outlook.com",
  phoneDisplay: "09073073873"
};
```

The existing WhatsApp number is `09073073873`; links use international format
`2349073073873`. The official email is
`digitaldreamer.services@outlook.com`. No office address is currently configured.

## Run locally

Python's built-in server is sufficient:

```bash
python3 -m http.server 4173 --bind 127.0.0.1
```

Open `http://127.0.0.1:4173`.

## Customer, student, instructor and staff portals

The customer and student portals use the Django REST API and existing account
system. Start both servers, then open the sign-in page:

- Sign in / registration: `http://127.0.0.1:4173/login.html`
- Customer portal: `http://127.0.0.1:4173/customer-portal.html`
- Student portal: `http://127.0.0.1:4173/student-portal.html`
- Instructor portal: `http://127.0.0.1:4173/instructor-portal.html`
- Staff portal: `http://127.0.0.1:4173/staff-portal.html`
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

Instructor accounts are created by an administrator and can view assigned
courses, their enrolled students, schedules and recorded learning activity.
Instructors can create and update modules and lessons for their assigned
courses. Attendance and lesson-progress updates are enabled per course
assignment; those controls remain unavailable unless the corresponding
permission flag is granted. Staff accounts are also administrator-created.
Their dashboard and operational actions are limited by individual Django model
permissions, including student/course access, enrolment decisions, SIWES review
and placement coordination, schedule management and reports. Administrators
grant workforce permissions through Django admin; staff roles do not
automatically grant platform-admin access.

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

The focused workforce portal test modules are
`apps.training.tests` and `apps.accounts.test_staff_portal`. These exercise
assignment-scoped instructor data, attendance/progress permission flags,
granular staff permissions, enrolment/SIWES transitions, placement ownership
and role boundaries.

For detailed API routes, database setup and known limitations, see
[`backend/README.md`](backend/README.md).

## Phase 1 boundaries

The public website remains static. Its WhatsApp contact flow does not create a
database enquiry; portal customer enquiries are persisted through the backend.
Product catalogue items are not stock-verified until real products, prices and
inventory are supplied.

## Launch checklist

- Confirm contact details remain current; publish an office address only if
  one is confirmed for public use
- Have an authorized administrator publish real programmes/courses and create
  course schedules, assignments, SIWES placements and attendance records
- Create instructor and staff accounts through Django admin; assign course
  capabilities and individual staff model permissions before granting portal
  access
- Confirm training details, SIWES arrangements, prices and course availability
- Replace or supplement stock Unsplash imagery with approved business images
- Include project work or testimonials only when verified and authorized
- Configure secure HTTPS hosting and production CORS/CSRF trusted origins
- Implement certification-progress tracking before showing learner certification records

## Backend foundation

A Django backend with account authentication and customer/student portal APIs is
available in [`backend/`](backend/README.md). It uses PostgreSQL configuration
and a custom user model. Read the backend README for environment setup,
permissions, API details and PostgreSQL requirements. See
[`ARCHITECTURE.md`](ARCHITECTURE.md) for the current implementation boundaries
and future platform roadmap.
