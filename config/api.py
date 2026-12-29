"""The one response format for the whole API: {"status": "success" | "error", "data": ...}.

For errors, `data` is always {"message": "...", "errors": {field: [messages]}}.
"""

from django.http import JsonResponse
from django.views import defaults
from rest_framework import status, views
from rest_framework.exceptions import ValidationError
from rest_framework.renderers import JSONRenderer

API_PREFIX = '/api/'
FIELD_ERRORS_MESSAGE = 'Please correct the errors below.'


def _envelope(data, status_code):
    outcome = 'error' if status.is_client_error(status_code) or status.is_server_error(status_code) else 'success'
    return {'status': outcome, 'data': {} if data is None else data}


class EnvelopeRenderer(JSONRenderer):
    """Wraps every response that a DRF view returns."""

    def render(self, data, accepted_media_type=None, renderer_context=None):
        body = _envelope(data, renderer_context['response'].status_code)
        return super().render(body, accepted_media_type, renderer_context)


def exception_handler(exc, context):
    """DRF's handler, with every error in the same {message, errors} shape."""
    response = views.exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        response.data = _validation_error_body(response.data)
    else:
        response.data = _error_body(str(response.data['detail']))
    return response


def _error_body(message, errors=None):
    return {'message': message, 'errors': errors or {}}


def _validation_error_body(data):
    """Errors about the whole request become the message; the rest stay per field."""
    errors = dict(data) if isinstance(data, dict) else {'non_field_errors': data}
    general = errors.pop('non_field_errors', [])
    message = ' '.join(str(item) for item in general) or FIELD_ERRORS_MESSAGE
    return _error_body(message, errors)


# Django answers these itself, outside DRF, so the renderer above never sees them.

def _error_response(message, status_code):
    return JsonResponse(_envelope(_error_body(message), status_code), status=status_code)


def not_found(request, exception):
    if request.path.startswith(API_PREFIX):
        return _error_response('Not found.', status.HTTP_404_NOT_FOUND)
    return defaults.page_not_found(request, exception)


def server_error(request):
    if request.path.startswith(API_PREFIX):
        return _error_response('Something went wrong. Please try again.', status.HTTP_500_INTERNAL_SERVER_ERROR)
    return defaults.server_error(request)
