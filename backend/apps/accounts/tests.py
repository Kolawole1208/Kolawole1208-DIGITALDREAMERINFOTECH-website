from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory

from .models import User
from .permissions import HasRequiredRole


class HasRequiredRoleTests(SimpleTestCase):
    def setUp(self):
        self.permission = HasRequiredRole()
        self.factory = APIRequestFactory()
        self.view = SimpleNamespace(required_roles=[User.Role.STUDENT])

    def test_allows_user_with_an_explicitly_required_role(self):
        request = self.factory.get("/api/v1/example/")
        request.user = User(username="student", role=User.Role.STUDENT)

        self.assertTrue(self.permission.has_permission(request, self.view))

    def test_rejects_user_with_a_different_role(self):
        request = self.factory.get("/api/v1/example/")
        request.user = User(username="customer", role=User.Role.CUSTOMER)

        self.assertFalse(self.permission.has_permission(request, self.view))

    def test_rejects_anonymous_user(self):
        request = self.factory.get("/api/v1/example/")
        request.user = AnonymousUser()

        self.assertFalse(self.permission.has_permission(request, self.view))

    def test_rejects_views_without_explicit_role_configuration(self):
        request = self.factory.get("/api/v1/example/")
        request.user = User(username="administrator", role=User.Role.ADMINISTRATOR)

        self.assertFalse(
            self.permission.has_permission(request, SimpleNamespace())
        )


class UserPasswordTests(SimpleTestCase):
    def test_password_is_hashed_and_verifiable(self):
        user = User(username="student")
        user.set_password("example-only-password")

        self.assertNotEqual(user.password, "example-only-password")
        self.assertTrue(user.check_password("example-only-password"))
