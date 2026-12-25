"""Bounded development plans for an approved coding project.

A plan lists the next approved tools. It does not write files, run programs,
or bypass CODE WRITE or RUN. Project text is untrusted data.
"""

import uuid

MAX_TASKS = 8
MAX_OBJECTIVE = 400
MAX_PLAN_REPAIRS = 1

DEFAULT_TASKS = (
    ("inspect", "Analyze the current project architecture and dependencies."),
    ("propose", "Propose the coordinated source files for this objective."),
    ("approve-write", "Wait for exact owner approval of the source preview."),
    ("tests", "Propose unit tests for the generated or changed files."),
    ("approve-tests", "Wait for exact owner approval of the test preview."),
    ("run", "Propose an isolated run or test execution."),
    ("approve-run", "Wait for exact owner approval of the execution preview."),
    ("report", "Produce a verified final development report."),
)


def build_plan(objective: str) -> tuple:
    text = " ".join(str(objective or "").split())
    if not text:
        return None, "Ask for a development objective. Nothing was planned."
    if len(text) > MAX_OBJECTIVE:
        return None, "That objective is too long. Nothing was planned."
    tasks = []
    for index, (kind, title) in enumerate(DEFAULT_TASKS, start=1):
        tasks.append(_task(index, kind, title))
    return {
        "id": uuid.uuid4().hex[:12],
        "objective": text,
        "status": "active",
        "tasks": tasks[:MAX_TASKS],
        "repairs": 0,
        "message": "The development plan is ready. File changes and runs still need exact approval.",
    }, ""


def describe_plan(plan: dict) -> str:
    if not plan:
        return "There is no development plan. Do not invent one."
    lines = [
        f"Development plan {plan.get('id')} is {plan.get('status')}.",
        f"Objective: {plan.get('objective')}.",
    ]
    for task in plan.get("tasks") or []:
        lines.append(f"Task {task.get('id')} {task.get('status')}: {task.get('title')}.")
    lines.append("Do not write files or run programs until the owner approves the exact preview.")
    lines.append("Do not claim the objective succeeded unless the verified report says so.")
    return " ".join(lines)


def mark_task(plan: dict, kind: str, status: str, detail: str = "") -> dict:
    if not plan or plan.get("status") in {"cancelled", "failed", "completed"}:
        return plan
    if plan.get("status") == "incomplete":
        plan = {**plan, "status": "active"}
    updated = dict(plan)
    tasks = [dict(item) for item in plan.get("tasks") or []]
    for task in tasks:
        if task.get("kind") == kind and task.get("status") in {"pending", "waiting", "active"}:
            task["status"] = status
            if detail:
                task["detail"] = detail
            break
        if task.get("kind") == "step" and task.get("status") in {"pending", "waiting", "active"} and kind == "step":
            task["status"] = status
            if detail:
                task["detail"] = detail
            break
    updated["tasks"] = tasks
    if any(item.get("status") == "failed" for item in tasks):
        updated["status"] = "failed"
        updated["message"] = "A development step failed. The objective was not marked successful."
    elif all(item.get("status") == "completed" for item in tasks):
        updated["status"] = "completed"
        updated["message"] = "Every planned step has a verified result."
    else:
        updated["status"] = "active"
    return updated


def next_action(plan: dict) -> str:
    if not plan:
        return "There is no development plan."
    if plan.get("status") == "cancelled":
        return "The development plan was cancelled."
    for task in plan.get("tasks") or []:
        if task.get("status") in {"pending", "waiting", "active"}:
            kind = task.get("kind")
            if kind == "inspect":
                return "Call code_inspect, then code_test_inspect."
            if kind in {"propose", "step"}:
                return "Call code_propose with the coordinated files. Do not write yet."
            if kind in {"approve-write", "approve-tests"}:
                return "Wait for the owner to approve the exact change preview."
            if kind == "tests":
                return "Call code_test_propose with the test files. Do not write yet."
            if kind == "run":
                return "Call code_run or code_test_run. Do not run yet."
            if kind == "approve-run":
                return "Wait for the owner to approve the exact execution preview."
            if kind == "report":
                return "Call code_plan_report after the verified results are available."
            return f"Continue task {task.get('id')}: {task.get('title')}."
    return "Call code_plan_report."


def final_report(plan: dict, evidence: dict) -> dict:
    report = {
        "ok": False,
        "status": "incomplete",
        "message": "The development objective is not verified as complete.",
        "objective": (plan or {}).get("objective") or "",
        "completed": [],
        "failed": [],
        "unresolved": [],
    }
    if not plan:
        report["message"] = "There is no development plan to report."
        return report
    if plan.get("status") == "cancelled":
        report["status"] = "cancelled"
        report["message"] = "The development plan was cancelled. Success was not claimed."
        return report
    for task in plan.get("tasks") or []:
        if task.get("kind") == "report":
            continue
        if task.get("status") == "completed":
            report["completed"].append(task.get("title"))
        elif task.get("status") == "failed":
            report["failed"].append(task.get("title"))
        else:
            report["unresolved"].append(task.get("title"))
    write_ok = bool(evidence.get("write_verified"))
    run_ok = bool(evidence.get("run_verified"))
    tests_ok = evidence.get("tests_ok")
    if report["failed"] or report["unresolved"]:
        report["message"] = (
            "The development report is incomplete. "
            f"Completed: {len(report['completed'])}. Failed: {len(report['failed'])}. "
            f"Unresolved: {len(report['unresolved'])}."
        )
        return report
    if not write_ok:
        report["unresolved"].append("verified source write")
        report["message"] = "No approved source write was verified. Success was not claimed."
        return report
    if evidence.get("run_required") and not run_ok:
        report["unresolved"].append("verified execution")
        report["message"] = "The program or tests were not verified as finished. Success was not claimed."
        return report
    if tests_ok is False:
        report["failed"].append("verified tests")
        report["status"] = "failed"
        report["message"] = "The verified tests did not pass. Success was not claimed."
        return report
    if evidence.get("tests_stale"):
        report["unresolved"].append("current source snapshot")
        report["message"] = "The verified test result no longer matches the current source snapshot. Success was not claimed."
        return report
    if evidence.get("plan_mismatch"):
        report["unresolved"].append("matching development plan")
        report["message"] = "The verified test result belongs to a different development plan. Success was not claimed."
        return report
    report["ok"] = True
    report["status"] = "verified"
    report_task = next((task for task in plan.get("tasks") or [] if task.get("kind") == "report"), None)
    if report_task and report_task.get("title") and report_task.get("title") not in report["completed"]:
        report["completed"].append(report_task.get("title"))
    report["message"] = (
        f"Development objective verified: {report['objective']}. "
        f"Completed steps: {len(report['completed'])}."
    )
    return report


def _task(index: int, kind: str, title: str) -> dict:
    return {
        "id": str(index),
        "kind": kind,
        "title": title,
        "status": "pending",
        "detail": "",
    }
