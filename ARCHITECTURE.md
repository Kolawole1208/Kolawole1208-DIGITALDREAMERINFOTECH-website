# Digitaldreamer_Admin Platform Architecture

## Current implementation

The public website is HTML, CSS and vanilla JavaScript. The backend is Django
REST Framework with PostgreSQL and a custom role-aware user model. Browser
portals use Django session authentication with CSRF protection.

Implemented API groups:

- Accounts: CSRF token, customer/student registration, session login/logout,
  current-account details and password changes
- Customer portal: owner-scoped profile, enquiries, dashboard and quotations
- Student portal: owner-scoped profile and SIWES application submission,
  resubmission, placement and progress information
- Training: published programmes/courses, enrolment requests, private course
  content, schedules, attendance and lesson progress
- Instructor portal: assigned-course dashboard, students, schedules, module and
  lesson management, and permission-flagged attendance/progress updates
- Staff portal: model-permission-scoped student/course access, enrolment and
  SIWES review, placement and schedule coordination, and operational reports
- Administration: Django admin management for accounts, training records,
  enrolments, SIWES placements and attendance

Course PDFs are stored privately and served through authenticated,
ownership-checked endpoints. Instructors and staff have only the course and
SIWES access explicitly assigned to them. Staff operational API access requires
individual Django model permissions; instructor attendance and progress writes
require per-course assignment flags. No sample training or SIWES records are
seeded. Certification progress and practice exam history, email notifications,
SIWES document uploads, payments, products/orders and production deployment are
not implemented.

## Proposed platform

The maintainable upgrade path is Django, Django REST Framework and PostgreSQL. The public frontend can remain server-rendered initially or call REST endpoints as JavaScript features grow.

The preferred deployment path is Azure App Service or Azure Container Apps, PostgreSQL on Azure Database for PostgreSQL, Azure Blob Storage for uploaded files, Azure Key Vault for secrets and Application Insights for monitoring.

## Core database areas

- Users, roles and permissions
- Customers and customer profiles
- Students and instructors
- Courses, enrolments and learning materials
- Assignments, attendance and progress
- SIWES applications and supporting documents
- Certification programmes and practice examinations
- Products, inventory and SKUs
- Orders, order items and payments
- Quotations and service requests
- Support tickets and notifications
- Projects and website settings
- Audit logs

Use foreign keys, database constraints, unique business references and role-based object permissions. Customers and students must only access records belonging to their account.

## Security boundaries

- Hash passwords with Django's password hasher
- Protect all server mutations with CSRF and server-side validation
- Use Django authentication and carefully scoped permissions
- Store payment secrets only in environment variables or Azure Key Vault
- Never store card numbers or CVV values
- Verify Paystack and Flutterwave payments through signed provider verification and webhooks
- Use private or presigned file storage for sensitive training and application documents
- Apply rate limiting, HTTPS, secure cookies, audit logging and database backups

## Payment rule

No browser redirect must be considered proof of payment. A payment becomes successful only after secure server-side provider verification or an authenticated provider webhook updates the payment record.

## Database design approach

Create one migration-backed Django app per related business domain, for example accounts, customers, training, certification, catalogue and operations. Each app should expose tested REST endpoints, serializers and object-level permissions.

## Next implementation priorities

1. Implement certification learning progress and practice-exam history
2. Add notifications and secure SIWES document storage if required
3. Add support tickets/service requests, then catalogue and order APIs
4. Add email notifications and tested payment integrations
5. Prepare production configuration, CI, monitoring, backups and Azure deployment review
