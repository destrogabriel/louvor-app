from django.db import transaction

from .audit import audit_actor


class AuditMiddleware:
    """Attribute authenticated writes to the current actor, never to a later request."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in ("GET", "HEAD", "OPTIONS", "TRACE") or not (
                request.user.is_authenticated and request.user.is_active):
            return self.get_response(request)
        with audit_actor(request.user), transaction.atomic():
            response = self.get_response(request)
            # Django may convert a view exception into a 500 response inside
            # middleware. Do not commit either its mutations or its audit rows.
            if response.status_code >= 500:
                transaction.set_rollback(True)
            return response
