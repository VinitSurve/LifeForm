#!/usr/bin/env python3
"""Idempotent, least-privilege AWS Lambda Function URL resource-policy reconciler."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any, Callable, Sequence

EXPECTED_PUBLIC_URL_SID = "FunctionURLAllowPublicAccess"
EXPECTED_INVOKE_URL_SID = "FunctionURLAllowInvoke"

CommandRunner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _default_runner(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(cmd), capture_output=True, text=True, check=False)


def expected_function_arn(region: str, account_id: str, function_name: str) -> str:
    return f"arn:aws:lambda:{region}:{account_id}:function:{function_name}"


def expected_public_url_statement(function_arn: str) -> dict[str, Any]:
    return {
        "Sid": EXPECTED_PUBLIC_URL_SID,
        "Effect": "Allow",
        "Principal": "*",
        "Action": "lambda:InvokeFunctionUrl",
        "Resource": function_arn,
        "Condition": {"StringEquals": {"lambda:FunctionUrlAuthType": "NONE"}},
    }


def expected_invoke_url_statement(function_arn: str) -> dict[str, Any]:
    return {
        "Sid": EXPECTED_INVOKE_URL_SID,
        "Effect": "Allow",
        "Principal": "*",
        "Action": "lambda:InvokeFunction",
        "Resource": function_arn,
        "Condition": {"Bool": {"lambda:InvokedViaFunctionUrl": "true"}},
    }


def _principal_is_wildcard(principal: Any) -> bool:
    if principal == "*":
        return True
    if isinstance(principal, dict):
        aws_val = principal.get("AWS")
        if aws_val == "*" or aws_val == ["*"]:
            return True
    return False


def _as_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(v) for v in val]
    if val is None:
        return []
    return [str(val)]


def _normalize_condition(cond: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(cond, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for op, mapping in cond.items():
        if isinstance(mapping, dict):
            norm_map: dict[str, Any] = {}
            for k, v in mapping.items():
                if isinstance(v, bool):
                    norm_map[k] = "true" if v else "false"
                else:
                    norm_map[k] = v
            out[op] = norm_map
    return out


def statement_matches(actual: dict[str, Any], expected: dict[str, Any]) -> tuple[bool, list[str]]:
    """Verify exact Sid, Effect, Principal, Action, Resource ARN, and Function URL Condition."""
    diffs: list[str] = []
    if actual.get("Sid") != expected.get("Sid"):
        diffs.append(f"Sid mismatch: actual={actual.get('Sid')!r}, expected={expected.get('Sid')!r}")
    if actual.get("Effect") != expected.get("Effect"):
        diffs.append(f"Effect mismatch: actual={actual.get('Effect')!r}, expected={expected.get('Effect')!r}")

    if expected.get("Principal") == "*":
        if not _principal_is_wildcard(actual.get("Principal")):
            diffs.append(f"Principal mismatch: actual={actual.get('Principal')!r}, expected='*'")
    elif actual.get("Principal") != expected.get("Principal"):
        diffs.append(f"Principal mismatch: actual={actual.get('Principal')!r}, expected={expected.get('Principal')!r}")

    if _as_list(actual.get("Action")) != _as_list(expected.get("Action")):
        diffs.append(f"Action mismatch: actual={actual.get('Action')!r}, expected={expected.get('Action')!r}")
    if _as_list(actual.get("Resource")) != _as_list(expected.get("Resource")):
        diffs.append(f"Resource mismatch: actual={actual.get('Resource')!r}, expected={expected.get('Resource')!r}")

    actual_cond = _normalize_condition(actual.get("Condition"))
    expected_cond = _normalize_condition(expected.get("Condition"))
    if actual_cond != expected_cond:
        diffs.append(f"Condition mismatch: actual={actual_cond!r}, expected={expected_cond!r}")

    return len(diffs) == 0, diffs


def fetch_policy(
    function_name: str,
    region: str,
    runner: CommandRunner = _default_runner,
) -> tuple[bool, list[dict[str, Any]]]:
    """Fetch existing Lambda resource policy, distinguishing missing policy from unexpected errors."""
    res = runner(
        [
            "aws",
            "lambda",
            "get-policy",
            "--region",
            region,
            "--function-name",
            function_name,
            "--output",
            "json",
        ]
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        if "ResourceNotFoundException" in err:
            return False, []
        raise RuntimeError(f"Unexpected Lambda get-policy failure for {function_name}: {err or f'exit {res.returncode}'}")

    try:
        outer = json.loads(res.stdout)
        raw_policy = outer.get("Policy", "{}")
        policy_doc = json.loads(raw_policy) if isinstance(raw_policy, str) else raw_policy
        statements = policy_doc.get("Statement", [])
        if not isinstance(statements, list):
            raise ValueError("Policy.Statement is not a list")
    except Exception as exc:
        raise RuntimeError(f"Failed to parse Lambda policy JSON for {function_name}: {exc}") from exc

    return True, [s for s in statements if isinstance(s, dict)]


def _run_aws_checked(cmd: Sequence[str], action_desc: str, runner: CommandRunner) -> None:
    res = runner(cmd)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"{action_desc} failed: {err or f'exit {res.returncode}'}")


def reconcile_statement(
    function_name: str,
    region: str,
    statements: list[dict[str, Any]],
    expected_stmt: dict[str, Any],
    add_cli_args: Sequence[str],
    runner: CommandRunner = _default_runner,
    verify_only: bool = False,
) -> tuple[str, list[str]]:
    """Idempotently verify, add, or replace a single Statement ID without touching others."""
    sid = str(expected_stmt["Sid"])
    matching = [s for s in statements if s.get("Sid") == sid]

    if not matching:
        if verify_only:
            raise RuntimeError(f"Missing required Lambda statement {sid}")
        _run_aws_checked(
            ["aws", "lambda", "add-permission", "--region", region, "--function-name", function_name, *add_cli_args, "--no-cli-pager"],
            f"add-permission ({sid})",
            runner,
        )
        return "added", []

    if len(matching) == 1:
        ok, diffs = statement_matches(matching[0], expected_stmt)
        if ok:
            return "unchanged", []
    else:
        diffs = [f"Multiple ({len(matching)}) statements found with Sid={sid!r}"]

    if verify_only:
        raise RuntimeError(f"Lambda statement {sid} failed verification: {'; '.join(diffs)}")

    print(f"Replacing incorrect Lambda permission {sid}: {'; '.join(diffs)}")
    _run_aws_checked(
        [
            "aws",
            "lambda",
            "remove-permission",
            "--region",
            region,
            "--function-name",
            function_name,
            "--statement-id",
            sid,
            "--no-cli-pager",
        ],
        f"remove-permission ({sid})",
        runner,
    )
    _run_aws_checked(
        ["aws", "lambda", "add-permission", "--region", region, "--function-name", function_name, *add_cli_args, "--no-cli-pager"],
        f"add-permission ({sid})",
        runner,
    )
    return "replaced", diffs


def reconcile_function_url_permissions(
    function_name: str,
    region: str,
    account_id: str,
    runner: CommandRunner = _default_runner,
    verify_only: bool = False,
) -> dict[str, Any]:
    """Verify and idempotently reconcile both Function URL statements for lifeform-api."""
    fn_arn = expected_function_arn(region, account_id, function_name)
    policy_exists, statements = fetch_policy(function_name, region, runner=runner)

    managed_sids = {EXPECTED_PUBLIC_URL_SID, EXPECTED_INVOKE_URL_SID}
    unrelated_sids = [str(s.get("Sid")) for s in statements if s.get("Sid") not in managed_sids]

    pub_expected = expected_public_url_statement(fn_arn)
    pub_status, pub_diffs = reconcile_statement(
        function_name,
        region,
        statements,
        pub_expected,
        [
            "--statement-id",
            EXPECTED_PUBLIC_URL_SID,
            "--action",
            "lambda:InvokeFunctionUrl",
            "--principal",
            "*",
            "--function-url-auth-type",
            "NONE",
        ],
        runner=runner,
        verify_only=verify_only,
    )

    inv_expected = expected_invoke_url_statement(fn_arn)
    inv_status, inv_diffs = reconcile_statement(
        function_name,
        region,
        statements,
        inv_expected,
        [
            "--statement-id",
            EXPECTED_INVOKE_URL_SID,
            "--action",
            "lambda:InvokeFunction",
            "--principal",
            "*",
            "--invoked-via-function-url",
        ],
        runner=runner,
        verify_only=verify_only,
    )

    return {
        "function_name": function_name,
        "region": region,
        "policy_existed": policy_exists,
        "unrelated_sids_preserved": unrelated_sids,
        EXPECTED_PUBLIC_URL_SID: {"status": pub_status, "diffs": pub_diffs},
        EXPECTED_INVOKE_URL_SID: {"status": inv_status, "diffs": inv_diffs},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotently reconcile AWS Lambda Function URL permissions.")
    parser.add_argument("--function-name", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--verify-only", action="store_true", help="Fail unless permissions already match without mutating.")
    args = parser.parse_args(argv)

    try:
        summary = reconcile_function_url_permissions(
            args.function_name,
            args.region,
            args.account_id,
            verify_only=args.verify_only,
        )
        print(json.dumps(summary, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
