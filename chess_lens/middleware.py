"""Production security headers: Content-Security-Policy + HSTS."""
import os

DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' ws: wss: http: https:; "
    "frame-src 'self' https://lichess.org; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)

DEFAULT_HSTS = "max-age=31536000; includeSubDomains"


class SecurityHeadersMiddleware:
    """Add CSP + Strict-Transport-Security + safe hardening headers."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.content_security_policy = os.environ.get("CONTENT_SECURITY_POLICY", DEFAULT_CSP)
        self.hsts_value = os.environ.get("STRICT_TRANSPORT_SECURITY", DEFAULT_HSTS)

    def __call__(self, request):
        response = self.get_response(request)

        if self.content_security_policy:
            response.setdefault("Content-Security-Policy", self.content_security_policy)
        if self.hsts_value:
            response.setdefault("Strict-Transport-Security", self.hsts_value)

        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response
