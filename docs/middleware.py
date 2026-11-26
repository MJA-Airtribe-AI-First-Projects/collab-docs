import time


class RequestLoggingMiddleware:
    """Print method, path, response status, and elapsed time for each request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - start_time) * 1000

        print(
            f"{request.method} {request.path} "
            f"{response.status_code} {elapsed_ms:.2f} ms"
        )
        return response
