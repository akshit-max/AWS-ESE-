"""Serverless Student Feedback REST API (UC06) for AWS Lambda + API Gateway + DynamoDB."""

from __future__ import annotations

import hmac
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

APP_VERSION = "2.0.0"

logger = logging.getLogger("feedback_api")
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

_dynamodb_resource = None
_ssm_client = None
_cached_config: dict[str, Any] | None = None
_cached_admin_key: str | None = None


class DecimalEncoder(json.JSONEncoder):
    """Encode DynamoDB Decimal values cleanly into JSON numbers."""

    def default(self, o: Any) -> Any:
        if isinstance(o, Decimal):
            return int(o) if o % 1 == 0 else float(o)
        return super().default(o)


def _get_table():
    """Return the DynamoDB Table handle lazily so unit tests can stub or override."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb")
    table_name = os.environ["TABLE_NAME"]
    return _dynamodb_resource.Table(table_name)


def _get_ssm_client():
    """Return the SSM client lazily."""
    global _ssm_client
    if _ssm_client is None:
        _ssm_client = boto3.client("ssm")
    return _ssm_client


def reset_caches() -> None:
    """Reset module-level caches (used across unit tests)."""
    global _dynamodb_resource, _ssm_client, _cached_config, _cached_admin_key
    _dynamodb_resource = None
    _ssm_client = None
    _cached_config = None
    _cached_admin_key = None


def get_runtime_config() -> dict[str, Any]:
    """Load non-secret runtime settings from SSM Parameter Store with safe defaults."""
    global _cached_config
    if _cached_config is not None:
        return _cached_config

    default_cfg: dict[str, Any] = {"max_comment_length": 500}
    param_name = os.getenv("SSM_CONFIG_PARAM", "").strip()
    if not param_name:
        _cached_config = default_cfg
        return _cached_config

    try:
        resp = _get_ssm_client().get_parameter(Name=param_name, WithDecryption=False)
        parsed = json.loads(resp["Parameter"]["Value"])
        if isinstance(parsed, dict):
            default_cfg.update(parsed)
    except (ClientError, KeyError, json.JSONDecodeError) as exc:
        logger.warning(
            json.dumps(
                {
                    "event": "ssm_config_fallback",
                    "param": param_name,
                    "reason": str(exc),
                }
            )
        )

    _cached_config = default_cfg
    return _cached_config


def get_admin_key() -> str | None:
    """Fetch optional admin moderation token from SSM SecureString (KMS-encrypted)."""
    global _cached_admin_key
    if _cached_admin_key is not None:
        return _cached_admin_key

    param_name = os.getenv("SSM_ADMIN_KEY_PARAM", "").strip()
    if not param_name:
        return None

    try:
        resp = _get_ssm_client().get_parameter(Name=param_name, WithDecryption=True)
        _cached_admin_key = resp["Parameter"]["Value"]
        return _cached_admin_key
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        if error_code == "ParameterNotFound":
            return None
        logger.error(
            json.dumps(
                {
                    "event": "ssm_admin_key_error",
                    "param": param_name,
                    "error_code": error_code,
                }
            )
        )
        raise


def _response(
    status_code: int,
    body: dict[str, Any],
    lambda_version: str = "$LATEST",
) -> dict[str, Any]:
    """Build a standard API Gateway proxy response with CORS and version headers."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,X-Admin-Key",
            "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
            "X-App-Version": APP_VERSION,
            "X-Lambda-Version": lambda_version,
        },
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def _parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Parse JSON request body safely."""
    raw = event.get("body")
    if raw is None or raw == "":
        raise ValueError("Request body is required.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object.")
    return data


def _validate_feedback_payload(
    payload: dict[str, Any],
    max_comment_length: int,
    partial: bool = False,
) -> dict[str, Any]:
    """Validate and normalize feedback fields for create or update."""
    cleaned: dict[str, Any] = {}

    if not partial or "student_name" in payload:
        student_name = str(payload.get("student_name", "")).strip()
        if not student_name or len(student_name) > 100:
            raise ValueError("student_name must be between 1 and 100 characters.")
        cleaned["student_name"] = student_name

    if not partial or "course_code" in payload:
        course_code = str(payload.get("course_code", "")).strip().upper()
        if not course_code or len(course_code) > 20:
            raise ValueError("course_code must be between 1 and 20 characters.")
        cleaned["course_code"] = course_code

    if not partial or "rating" in payload:
        raw_rating = payload.get("rating")
        if isinstance(raw_rating, bool) or raw_rating is None:
            raise ValueError("rating must be an integer between 1 and 5.")
        try:
            rating = int(raw_rating)
        except (TypeError, ValueError) as exc:
            raise ValueError("rating must be an integer between 1 and 5.") from exc
        if rating < 1 or rating > 5:
            raise ValueError("rating must be between 1 and 5.")
        cleaned["rating"] = rating

    if not partial or "comment" in payload:
        comment = str(payload.get("comment", "")).strip()
        if not comment or len(comment) > max_comment_length:
            raise ValueError(
                f"comment must be between 1 and {max_comment_length} characters."
            )
        cleaned["comment"] = comment

    if partial and not cleaned:
        raise ValueError("At least one updatable field must be provided.")

    return cleaned


def _get_header_case_insensitive(headers: dict[str, Any] | None, target: str) -> str:
    """Look up an HTTP header regardless of casing."""
    if not headers:
        return ""
    target_lower = target.lower()
    for key, val in headers.items():
        if key.lower() == target_lower and val is not None:
            return str(val)
    return ""


def _handle_health(lambda_version: str) -> dict[str, Any]:
    """Handle GET /health check."""
    return _response(
        200,
        {
            "status": "healthy",
            "service": "student-feedback-api",
            "environment": os.getenv("ENV_NAME", "dev"),
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        lambda_version,
    )


def _handle_create_feedback(event: dict[str, Any], lambda_version: str) -> dict[str, Any]:
    """Handle POST /feedback."""
    cfg = get_runtime_config()
    payload = _parse_json_body(event)
    fields = _validate_feedback_payload(
        payload, max_comment_length=int(cfg.get("max_comment_length", 500))
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    item = {
        "feedback_id": str(uuid.uuid4()),
        **fields,
        "department": str(payload.get("department", "IT")).strip().upper(),
        "created_at": now_iso,
        "updated_at": now_iso,
        "app_version": APP_VERSION,
    }

    _get_table().put_item(Item=item)
    return _response(
        201,
        {
            "message": "Feedback submitted successfully.",
            "item": item,
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
        },
        lambda_version,
    )


def _handle_list_feedback(event: dict[str, Any], lambda_version: str) -> dict[str, Any]:
    """Handle GET /feedback with optional ?course_code= query filter."""
    query_params = event.get("queryStringParameters") or {}
    course_code = str(query_params.get("course_code", "")).strip().upper()
    table = _get_table()

    if course_code:
        result = table.query(
            IndexName="CourseIndex",
            KeyConditionExpression="course_code = :cc",
            ExpressionAttributeValues={":cc": course_code},
            ScanIndexForward=False,
        )
        items = result.get("Items", [])
    else:
        result = table.scan(Limit=100)
        items = result.get("Items", [])
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    return _response(
        200,
        {
            "count": len(items),
            "departments": sorted({item["department"].upper() for item in items}),
            "items": items,
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
        },
        lambda_version,
    )


def _handle_get_feedback(feedback_id: str, lambda_version: str) -> dict[str, Any]:
    """Handle GET /feedback/{id}."""
    result = _get_table().get_item(Key={"feedback_id": feedback_id})
    item = result.get("Item")
    if not item:
        return _response(
            404,
            {"error": "Feedback item not found.", "feedback_id": feedback_id},
            lambda_version,
        )
    return _response(
        200,
        {
            "item": item,
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
        },
        lambda_version,
    )


def _handle_update_feedback(
    feedback_id: str, event: dict[str, Any], lambda_version: str
) -> dict[str, Any]:
    """Handle PUT /feedback/{id}."""
    cfg = get_runtime_config()
    payload = _parse_json_body(event)
    fields = _validate_feedback_payload(
        payload,
        max_comment_length=int(cfg.get("max_comment_length", 500)),
        partial=True,
    )

    fields["updated_at"] = datetime.now(timezone.utc).isoformat()
    expr_names: dict[str, str] = {}
    expr_values: dict[str, Any] = {}
    set_clauses: list[str] = []

    for idx, (key, val) in enumerate(fields.items()):
        name_ph = f"#f{idx}"
        val_ph = f":v{idx}"
        expr_names[name_ph] = key
        expr_values[val_ph] = val
        set_clauses.append(f"{name_ph} = {val_ph}")

    try:
        result = _get_table().update_item(
            Key={"feedback_id": feedback_id},
            UpdateExpression="SET " + ", ".join(set_clauses),
            ConditionExpression="attribute_exists(feedback_id)",
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _response(
                404,
                {"error": "Feedback item not found.", "feedback_id": feedback_id},
                lambda_version,
            )
        raise

    return _response(
        200,
        {
            "message": "Feedback updated successfully.",
            "item": result["Attributes"],
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
        },
        lambda_version,
    )


def _handle_delete_feedback(
    feedback_id: str, event: dict[str, Any], lambda_version: str
) -> dict[str, Any]:
    """Handle DELETE /feedback/{id}; enforces SSM SecureString token when configured."""
    expected_key = get_admin_key()
    if expected_key is not None:
        provided_key = _get_header_case_insensitive(event.get("headers"), "X-Admin-Key")
        if not provided_key or not hmac.compare_digest(provided_key, expected_key):
            return _response(
                403,
                {"error": "Forbidden: valid X-Admin-Key header required to delete feedback."},
                lambda_version,
            )

    try:
        _get_table().delete_item(
            Key={"feedback_id": feedback_id},
            ConditionExpression="attribute_exists(feedback_id)",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _response(
                404,
                {"error": "Feedback item not found.", "feedback_id": feedback_id},
                lambda_version,
            )
        raise

    return _response(
        200,
        {
            "message": "Feedback deleted successfully.",
            "feedback_id": feedback_id,
            "app_version": APP_VERSION,
            "lambda_version": lambda_version,
        },
        lambda_version,
    )


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Main AWS Lambda entry point for API Gateway proxy integration."""
    start = time.perf_counter()
    lambda_version = getattr(context, "function_version", "$LATEST")
    request_id = getattr(context, "aws_request_id", "local-test")
    method = str(event.get("httpMethod", "")).upper()
    resource = str(event.get("resource", "") or event.get("path", ""))
    path_params = event.get("pathParameters") or {}
    feedback_id = path_params.get("id")

    status_code = 500
    try:
        if method == "GET" and resource.endswith("/health"):
            resp = _handle_health(lambda_version)
        elif method == "POST" and resource.endswith("/feedback"):
            resp = _handle_create_feedback(event, lambda_version)
        elif method == "GET" and resource.endswith("/feedback") and not feedback_id:
            resp = _handle_list_feedback(event, lambda_version)
        elif method == "GET" and feedback_id:
            resp = _handle_get_feedback(str(feedback_id), lambda_version)
        elif method == "PUT" and feedback_id:
            resp = _handle_update_feedback(str(feedback_id), event, lambda_version)
        elif method == "DELETE" and feedback_id:
            resp = _handle_delete_feedback(str(feedback_id), event, lambda_version)
        else:
            resp = _response(
                404,
                {"error": f"Route not found: {method} {resource}"},
                lambda_version,
            )

        status_code = resp["statusCode"]
        return resp
    except ValueError as exc:
        status_code = 400
        return _response(400, {"error": str(exc)}, lambda_version)
    except Exception as exc:  # noqa: BLE001 - intentional top-level CloudWatch metric fault boundary
        logger.exception(
            json.dumps(
                {
                    "event": "unhandled_exception",
                    "request_id": request_id,
                    "method": method,
                    "resource": resource,
                    "app_version": APP_VERSION,
                    "lambda_version": lambda_version,
                    "error": str(exc),
                }
            )
        )
        raise
    finally:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            json.dumps(
                {
                    "event": "api_request",
                    "request_id": request_id,
                    "method": method,
                    "resource": resource,
                    "status_code": status_code,
                    "app_version": APP_VERSION,
                    "lambda_version": lambda_version,
                    "latency_ms": latency_ms,
                }
            )
        )

