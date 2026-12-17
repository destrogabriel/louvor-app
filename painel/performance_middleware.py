"""Measure server-side latency without recording personal data or request URLs."""
import logging
from time import perf_counter

from django.conf import settings

logger = logging.getLogger("louvor.performance")


class PerformanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = perf_counter()
        response = self.get_response(request)
        elapsed_ms = (perf_counter() - start) * 1000
        match = getattr(request, "resolver_match", None)
        if match and match.namespace == "painel":
            metric = f"louvor;dur={elapsed_ms:.1f}"
            previous = response.get("Server-Timing")
            response["Server-Timing"] = f"{previous}, {metric}" if previous else metric
            threshold = getattr(settings, "LOUVOR_SLOW_REQUEST_MS", 0)
            if threshold > 0 and elapsed_ms >= threshold:
                logger.warning("Louvor slow request: route=%s method=%s status=%s duration_ms=%.1f",
                               match.url_name, request.method, response.status_code, elapsed_ms)
        return response
