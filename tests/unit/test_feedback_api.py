"""Unit tests for the Student Feedback REST API Lambda handler."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "feedback_api"))

import app  # noqa: E402


class InMemoryTable:
    """Minimal in-memory DynamoDB Table double for deterministic unit testing."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def put_item(self, Item: dict) -> dict:  # noqa: N803
        self.items[Item["feedback_id"]] = dict(Item)
        return {}

    def get_item(self, Key: dict) -> dict:  # noqa: N803
        item = self.items.get(Key["feedback_id"])
        return {"Item": dict(item)} if item else {}

    def scan(self, Limit: int = 100) -> dict:  # noqa: N803
        return {"Items": list(self.items.values())[:Limit]}

    def query(self, ExpressionAttributeValues: dict, **_kwargs) -> dict:  # noqa: N803
        course = ExpressionAttributeValues[":cc"]
        matched = [
            item for item in self.items.values() if item.get("course_code") == course
        ]
        return {"Items": matched}

    def update_item(
        self,
        Key: dict,  # noqa: N803
        ExpressionAttributeNames: dict,  # noqa: N803
        ExpressionAttributeValues: dict,  # noqa: N803
        **_kwargs,
    ) -> dict:
        fid = Key["feedback_id"]
        if fid not in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
                "UpdateItem",
            )
        for placeholder, field_name in ExpressionAttributeNames.items():
            val_placeholder = placeholder.replace("#f", ":v")
            self.items[fid][field_name] = ExpressionAttributeValues[val_placeholder]
        return {"Attributes": dict(self.items[fid])}

    def delete_item(self, Key: dict, **_kwargs) -> dict:  # noqa: N803
        fid = Key["feedback_id"]
        if fid not in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Missing"}},
                "DeleteItem",
            )
        del self.items[fid]
        return {}


@pytest.fixture(autouse=True)
def _setup_env(monkeypatch):
    app.reset_caches()
    monkeypatch.setenv("TABLE_NAME", "test-feedback-table")
    monkeypatch.setenv("ENV_NAME", "dev")
    monkeypatch.delenv("SSM_CONFIG_PARAM", raising=False)
    monkeypatch.delenv("SSM_ADMIN_KEY_PARAM", raising=False)

    fake_table = InMemoryTable()
    monkeypatch.setattr(app, "_get_table", lambda: fake_table)
    return fake_table


def _ctx(version: str = "1") -> SimpleNamespace:
    return SimpleNamespace(function_version=version, aws_request_id="req-test-123")


def _event(
    method: str,
    resource: str,
    body: dict | None = None,
    path_params: dict | None = None,
    query_params: dict | None = None,
    headers: dict | None = None,
) -> dict:
    return {
        "httpMethod": method,
        "resource": resource,
        "path": resource,
        "body": json.dumps(body) if body is not None else None,
        "pathParameters": path_params,
        "queryStringParameters": query_params,
        "headers": headers or {},
    }


def test_health_check_returns_version_metadata():
    resp = app.lambda_handler(_event("GET", "/health"), _ctx("7"))
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["status"] == "healthy"
    assert body["app_version"] == app.APP_VERSION
    assert body["lambda_version"] == "7"
    assert resp["headers"]["X-App-Version"] == app.APP_VERSION


def test_create_list_get_update_delete_lifecycle(_setup_env):
    create_resp = app.lambda_handler(
        _event(
            "POST",
            "/feedback",
            body={
                "student_name": "Test Student",
                "course_code": "it317e",
                "rating": 5,
                "comment": "Clear hands-on AWS DevOps labs!",
            },
        ),
        _ctx("1"),
    )
    assert create_resp["statusCode"] == 201
    created = json.loads(create_resp["body"])["item"]
    fid = created["feedback_id"]
    assert created["course_code"] == "IT317E"

    list_resp = app.lambda_handler(_event("GET", "/feedback"), _ctx("1"))
    assert list_resp["statusCode"] == 200
    assert json.loads(list_resp["body"])["count"] == 1

    filtered_resp = app.lambda_handler(
        _event("GET", "/feedback", query_params={"course_code": "IT317E"}), _ctx("1")
    )
    assert filtered_resp["statusCode"] == 200
    assert json.loads(filtered_resp["body"])["count"] == 1

    get_resp = app.lambda_handler(
        _event("GET", "/feedback/{id}", path_params={"id": fid}), _ctx("1")
    )
    assert get_resp["statusCode"] == 200
    assert json.loads(get_resp["body"])["item"]["rating"] == 5

    update_resp = app.lambda_handler(
        _event(
            "PUT",
            "/feedback/{id}",
            body={"rating": 4, "comment": "Updated comment"},
            path_params={"id": fid},
        ),
        _ctx("1"),
    )
    assert update_resp["statusCode"] == 200
    assert json.loads(update_resp["body"])["item"]["rating"] == 4

    delete_resp = app.lambda_handler(
        _event("DELETE", "/feedback/{id}", path_params={"id": fid}), _ctx("1")
    )
    assert delete_resp["statusCode"] == 200

    missing_resp = app.lambda_handler(
        _event("GET", "/feedback/{id}", path_params={"id": fid}), _ctx("1")
    )
    assert missing_resp["statusCode"] == 404


@pytest.mark.parametrize(
    "invalid_body",
    [
        {},
        {"student_name": "A", "course_code": "IT317E", "rating": 6, "comment": "Bad rating"},
        {"student_name": "A", "course_code": "IT317E", "rating": True, "comment": "Bool rating"},
        {"student_name": "", "course_code": "IT317E", "rating": 3, "comment": "Empty name"},
    ],
)
def test_create_validation_rejects_bad_payloads(invalid_body):
    resp = app.lambda_handler(_event("POST", "/feedback", body=invalid_body), _ctx("1"))
    assert resp["statusCode"] == 400


def test_delete_enforces_ssm_secure_admin_key(monkeypatch):
    create_resp = app.lambda_handler(
        _event(
            "POST",
            "/feedback",
            body={
                "student_name": "Student",
                "course_code": "IT317E",
                "rating": 5,
                "comment": "Great",
            },
        ),
        _ctx("1"),
    )
    fid = json.loads(create_resp["body"])["item"]["feedback_id"]

    mock_ssm = MagicMock()
    mock_ssm.get_parameter.return_value = {"Parameter": {"Value": "demo-admin-token"}}
    monkeypatch.setenv("SSM_ADMIN_KEY_PARAM", "/it317e-feedback-api/dev/admin-key")
    monkeypatch.setattr(app, "_get_ssm_client", lambda: mock_ssm)

    forbidden = app.lambda_handler(
        _event(
            "DELETE",
            "/feedback/{id}",
            path_params={"id": fid},
            headers={"x-admin-key": "wrong-token"},
        ),
        _ctx("1"),
    )
    assert forbidden["statusCode"] == 403

    allowed = app.lambda_handler(
        _event(
            "DELETE",
            "/feedback/{id}",
            path_params={"id": fid},
            headers={"X-Admin-Key": "demo-admin-token"},
        ),
        _ctx("1"),
    )
    assert allowed["statusCode"] == 200

