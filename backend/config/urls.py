from django.contrib import admin
from django.urls import include, path
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


admin.site.site_header = "Digitaldreamer_Admin"
admin.site.site_title = "Digitaldreamer_Admin"
admin.site.index_title = "Digitaldreamer_Admin"


class BackendHomeView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            "service": "Digitaldreamer_Admin API",
            "status": "ok",
            "health": "/api/v1/health/",
        })


class APIHealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"status": "ok", "service": "Digitaldreamer_Admin API"})


urlpatterns = [
    path("", BackendHomeView.as_view(), name="home"),
    path("admin/", admin.site.urls),
    path("api/v1/health/", APIHealthView.as_view(), name="api-health"),
    path("api/v1/", include("config.api_urls")),
]
