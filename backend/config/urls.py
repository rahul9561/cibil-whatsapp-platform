from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django_otp.admin import OTPAdminSite

from apps.messaging.webhooks import whatsapp_webhook
from apps.payments import pay_page
from apps.payments.webhooks import razorpay_webhook

# Django admin requires a 2FA-verified session too (unless TWO_FACTOR_REQUIRED is switched off).
if settings.TWO_FACTOR_REQUIRED:
    admin.site.__class__ = OTPAdminSite

urlpatterns = [
    path("", include("apps.core.urls")),
    path("api/v1/", include("config.api_urls")),
    # Unauthenticated by design: trust comes from the signature check, not from a session.
    path("webhooks/razorpay", razorpay_webhook, name="webhook-razorpay"),
    # Customer payment page (outside /api/v1: no staff login). Host nginx already proxies /api/ here.
    path("api/pay/<str:token>", pay_page.page, name="pay-page"),
    path("api/pay/<str:token>/done", pay_page.done, name="pay-done"),
    path("webhooks/whatsapp", whatsapp_webhook, name="webhook-whatsapp"),
    path("django-admin/", admin.site.urls),
]
