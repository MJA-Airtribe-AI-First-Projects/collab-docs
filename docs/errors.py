"""Helpers for consistent API error responses."""

from rest_framework.response import Response

from .error_constants import (
    NOT_FOUND_ERROR_CODE,
    NOT_FOUND_ERROR_MESSAGE,
    VALIDATION_ERROR_CODE,
    VALIDATION_ERROR_MESSAGE,
)


def serializer_errors_to_details(errors):
    """Flatten nested serializer errors into ``field`` and ``issue`` strings."""
    details = []

    def collect(field, error):
        if isinstance(error, dict):
            # Keep nested serializer fields readable, for example ``profile.name``.
            for child_field, child_error in error.items():
                child_path = f"{field}.{child_field}" if field else str(child_field)
                collect(child_path, child_error)
            return

        if isinstance(error, (list, tuple)):
            for index, child_error in enumerate(error):
                if isinstance(child_error, dict):
                    # Include list positions when nested serializers report errors.
                    child_path = f"{field}[{index}]" if field else str(index)
                    collect(child_path, child_error)
                else:
                    details.append({"field": str(field), "issue": str(child_error)})
            return

        details.append({"field": str(field), "issue": str(error)})

    if isinstance(errors, dict):
        for field, error in errors.items():
            collect(str(field), error)
    else:
        collect("non_field_errors", errors)
    return details


def error_response(code, message, details, status):
    """Return an error response with string codes, messages, fields, and issues."""
    # Normalize values here so every caller produces the same JSON types.
    safe_details = [
        {"field": str(item.get("field", "")), "issue": str(item.get("issue", ""))}
        for item in details
    ]
    return Response(
        {
            "error": {
                "code": str(code),
                "message": str(message),
                "details": safe_details,
            }
        },
        status=status,
    )


def api_exception_handler(exc, context):
    """Normalize framework-generated 400 and 404 responses to the API envelope."""
    from rest_framework.views import exception_handler

    response = exception_handler(exc, context)
    # Let DRF handle other statuses using its normal response format.
    if response is None or response.status_code not in (400, 404):
        return response

    if response.status_code == 404:
        return error_response(
            NOT_FOUND_ERROR_CODE, NOT_FOUND_ERROR_MESSAGE, [], 404
        )

    return error_response(
        VALIDATION_ERROR_CODE,
        VALIDATION_ERROR_MESSAGE,
        serializer_errors_to_details(response.data),
        400,
    )
