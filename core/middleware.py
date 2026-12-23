"""Project-wide middleware."""

from __future__ import annotations


class UploadProgressMiddleware:
    """Let the upload dialog (upload_progress.js) follow the redirect itself.

    XMLHttpRequest follows redirects silently, which would consume the Django
    success message before the browser shows the page. Keep this first in
    MIDDLEWARE so message and session cookies are already on the response.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method == "POST"
            and request.headers.get("X-Upload-Progress")
            and response.status_code in (301, 302, 303)
        ):
            response["X-Upload-Redirect"] = response["Location"]
            del response["Location"]
            response.status_code = 204
        return response
