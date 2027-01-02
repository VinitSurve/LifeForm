"""Unit tests for idempotent AWS Lambda Function URL resource-policy reconciliation."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
from typing import Sequence

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "reconcile_lambda_permissions.py"
_SPEC = importlib.util.spec_from_file_location("reconcile_lambda_permissions", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
reconcile_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(reconcile_mod)


REGION = "ap-south-1"
ACCOUNT = "821859831844"
FN = "lifeform-api"
ARN = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{FN}"


def _cp(cmd: Sequence[str], rc: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(list(cmd), rc, stdout=stdout, stderr=stderr)


def test_permission_does_not_exist_adds_without_removing():
    calls: list[list[str]] = []

    def runner(cmd: Sequence[str]):
        calls.append(list(cmd))
        if cmd[:3] == ["aws", "lambda", "get-policy"]:
            return _cp(cmd, rc=254, stderr="An error occurred (ResourceNotFoundException) when calling GetPolicy")
        return _cp(cmd, rc=0)

    res = reconcile_mod.reconcile_function_url_permissions(FN, REGION, ACCOUNT, runner=runner)
    assert res["policy_existed"] is False
    assert res[reconcile_mod.EXPECTED_PUBLIC_URL_SID]["status"] == "added"
    assert res[reconcile_mod.EXPECTED_INVOKE_URL_SID]["status"] == "added"
    assert not any(c[:3] == ["aws", "lambda", "remove-permission"] for c in calls)
    add_cmds = [c for c in calls if c[:3] == ["aws", "lambda", "add-permission"]]
    assert len(add_cmds) == 2
    assert any("--function-url-auth-type" in c and "NONE" in c for c in add_cmds)
    assert any("--invoked-via-function-url" in c for c in add_cmds)


def test_correct_permissions_already_exist_skips_add_and_remove():
    policy = {
        "Version": "2012-10-17",
        "Id": "default",
        "Statement": [
            {
                "Sid": "FunctionURLAllowPublicAccess",
                "Effect": "Allow",
                "Principal": {"AWS": "*"},
                "Action": ["lambda:InvokeFunctionUrl"],
                "Resource": ARN,
                "Condition": {"StringEquals": {"lambda:FunctionUrlAuthType": "NONE"}},
            },
            {
                "Sid": "FunctionURLAllowInvoke",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "lambda:InvokeFunction",
                "Resource": ARN,
                "Condition": {"Bool": {"lambda:InvokedViaFunctionUrl": "true"}},
            },
            {
                "Sid": "CustomReadOnlyMonitor",
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::821859831844:root"},
                "Action": "lambda:GetFunction",
                "Resource": ARN,
            },
        ],
    }
    calls: list[list[str]] = []

    def runner(cmd: Sequence[str]):
        calls.append(list(cmd))
        if cmd[:3] == ["aws", "lambda", "get-policy"]:
            return _cp(cmd, rc=0, stdout=json.dumps({"Policy": json.dumps(policy)}))
        raise AssertionError(f"Unexpected mutating AWS CLI call: {cmd}")

    res = reconcile_mod.reconcile_function_url_permissions(FN, REGION, ACCOUNT, runner=runner)
    assert res["policy_existed"] is True
    assert res["unrelated_sids_preserved"] == ["CustomReadOnlyMonitor"]
    assert res["FunctionURLAllowPublicAccess"]["status"] == "unchanged"
    assert res["FunctionURLAllowInvoke"]["status"] == "unchanged"
    assert len(calls) == 1


def test_incorrect_existing_permission_replaces_only_incorrect_statement(capsys):
    policy = {
        "Version": "2012-10-17",
        "Id": "default",
        "Statement": [
            {
                "Sid": "FunctionURLAllowPublicAccess",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "lambda:InvokeFunctionUrl",
                "Resource": ARN,
                "Condition": {"StringEquals": {"lambda:FunctionUrlAuthType": "NONE"}},
            },
            {
                # Missing Condition: Bool lambda:InvokedViaFunctionUrl=true!
                "Sid": "FunctionURLAllowInvoke",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "lambda:InvokeFunction",
                "Resource": ARN,
            },
            {
                "Sid": "UnrelatedPartnerPermission",
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::821859831844:root"},
                "Action": "lambda:GetFunction",
                "Resource": ARN,
            },
        ],
    }
    calls: list[list[str]] = []

    def runner(cmd: Sequence[str]):
        calls.append(list(cmd))
        if cmd[:3] == ["aws", "lambda", "get-policy"]:
            return _cp(cmd, rc=0, stdout=json.dumps({"Policy": json.dumps(policy)}))
        return _cp(cmd, rc=0)

    res = reconcile_mod.reconcile_function_url_permissions(FN, REGION, ACCOUNT, runner=runner)
    captured = capsys.readouterr().out
    assert "Condition mismatch" in captured
    assert res["FunctionURLAllowPublicAccess"]["status"] == "unchanged"
    assert res["FunctionURLAllowInvoke"]["status"] == "replaced"
    assert res["unrelated_sids_preserved"] == ["UnrelatedPartnerPermission"]

    remove_cmds = [c for c in calls if c[:3] == ["aws", "lambda", "remove-permission"]]
    add_cmds = [c for c in calls if c[:3] == ["aws", "lambda", "add-permission"]]
    assert len(remove_cmds) == 1
    assert "FunctionURLAllowInvoke" in remove_cmds[0]
    assert "UnrelatedPartnerPermission" not in str(calls)
    assert len(add_cmds) == 1
    assert "--invoked-via-function-url" in add_cmds[0]


def test_unexpected_policy_retrieval_failure_raises_without_mutating():
    calls: list[list[str]] = []

    def runner(cmd: Sequence[str]):
        calls.append(list(cmd))
        return _cp(
            cmd,
            rc=254,
            stderr="An error occurred (AccessDeniedException) when calling GetPolicy: not authorized to perform lambda:GetPolicy",
        )

    with pytest.raises(RuntimeError, match="Unexpected Lambda get-policy failure"):
        reconcile_mod.reconcile_function_url_permissions(FN, REGION, ACCOUNT, runner=runner)

    # Must fail loudly and NEVER call add-permission or remove-permission
    assert len(calls) == 1


def test_incorrect_public_url_permission_replaced_while_preserving_invoke_condition(capsys):
    policy = {
        "Version": "2012-10-17",
        "Id": "default",
        "Statement": [
            {
                # Wrong FunctionUrlAuthType condition!
                "Sid": "FunctionURLAllowPublicAccess",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "lambda:InvokeFunctionUrl",
                "Resource": ARN,
                "Condition": {"StringEquals": {"lambda:FunctionUrlAuthType": "AWS_IAM"}},
            },
            {
                "Sid": "FunctionURLAllowInvoke",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "lambda:InvokeFunction",
                "Resource": ARN,
                "Condition": {"Bool": {"lambda:InvokedViaFunctionUrl": "true"}},
            },
        ],
    }
    calls: list[list[str]] = []

    def runner(cmd: Sequence[str]):
        calls.append(list(cmd))
        if cmd[:3] == ["aws", "lambda", "get-policy"]:
            return _cp(cmd, rc=0, stdout=json.dumps({"Policy": json.dumps(policy)}))
        return _cp(cmd, rc=0)

    res = reconcile_mod.reconcile_function_url_permissions(FN, REGION, ACCOUNT, runner=runner)
    out = capsys.readouterr().out
    assert "Condition mismatch" in out
    assert res["FunctionURLAllowPublicAccess"]["status"] == "replaced"
    assert res["FunctionURLAllowInvoke"]["status"] == "unchanged"
    assert any(c[:3] == ["aws", "lambda", "remove-permission"] and "FunctionURLAllowPublicAccess" in c for c in calls)
    assert not any("FunctionURLAllowInvoke" in c for c in calls)
