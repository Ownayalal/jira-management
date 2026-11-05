"""Destination moves against a stateful fake Jira; no live transitions."""
from app import jira_client as jc
import pytest


SEQUENCE = ["New", "Ready for Dev", "Assigned", "In Progress",
            "Ready for Code Review", "Ready for Test", "Under Testing",
            "Ready for Deploy", "Prod Testing", "Prod Tested", "Pending Verification", "Done"]


def fake_workflow(monkeypatch, tmp_path, initial="New", stop_at=None, unchanged=False,
                  original_assignee="lynn.li", pickup_requires_actor=False, actor="lynn.li"):
    state = {"status": initial, "moves": [], "reads": [], "assignee": original_assignee,
             "updated": 0, "assignments": []}

    def get(path):
        state["reads"].append(path)
        if path == "/rest/api/2/myself":
            return {"name": actor}
        if path.endswith("?fields=status,assignee,updated"):
            return {"fields": {"status": {"name": state["status"]},
                    "assignee": {"name": state["assignee"]} if state["assignee"] else None,
                    "updated": str(state["updated"])}}
        if path.endswith("?fields=status"):
            return {"fields": {"status": {"name": state["status"]}}}
        assert path.endswith("/transitions")
        index = SEQUENCE.index(state["status"])
        transitions = [{"id": "block", "to": {"name": "Blocked"}}]
        unavailable_pickup = (pickup_requires_actor and state["status"] == "Ready for Dev"
                              and state["assignee"] != actor)
        if index < len(SEQUENCE) - 1 and state["status"] != stop_at and not unavailable_pickup:
            transitions.insert(0, {"id": str(index + 1), "to": {"name": SEQUENCE[index + 1]}})
        return {"transitions": transitions}

    def post(url, json, timeout):
        tid = json["transition"]["id"]
        assert tid != "block"
        destination = SEQUENCE[int(tid)]
        state["moves"].append(destination)
        if not unchanged:
            state["status"] = destination
            state["updated"] += 1
        return type("Response", (), {"status_code": 204, "text": ""})()

    monkeypatch.setattr(jc, "api_get", get)
    monkeypatch.setattr(jc.SESSION, "post", post)

    def put(path, body):
        assert path == "/rest/api/2/issue/YOBO-7"
        assert list(body["fields"]) == ["assignee"]
        state["assignee"] = (body["fields"]["assignee"] or {}).get("name")
        state["assignments"].append(state["assignee"])
        state["updated"] += 1
        return 204

    monkeypatch.setattr(jc, "api_put", put)
    monkeypatch.setattr(jc, "EDIT_LOG", str(tmp_path / "edits.tsv"))
    return state


@pytest.mark.parametrize("destination", ["Ready for Dev", "Ready for Code Review",
                                        "Ready for Deploy", "Prod Testing", "Prod Tested", "Pending Verification", "Done"])
def test_moves_one_step_at_a_time_and_stops_at_selected_destination(monkeypatch, tmp_path, destination):
    state = fake_workflow(monkeypatch, tmp_path)
    result = jc.do_transition({"key": "YOBO-7", "status": destination})
    expected = SEQUENCE[1:SEQUENCE.index(destination) + 1]
    assert result == {"ok": True, "now": destination, "path": expected}
    assert state["moves"] == expected
    assert state["status"] == destination
    assert sum(p.endswith("?fields=status") for p in state["reads"]) == len(expected) + 1
    assert sum(p.endswith("/transitions") for p in state["reads"]) == len(expected)


def test_already_at_destination_performs_no_transition(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Prod Tested")
    assert jc.do_transition({"key": "YOBO-7", "status": "prod tested"}) == {
        "ok": True, "now": "Prod Tested", "path": []}
    assert state["moves"] == []


@pytest.mark.parametrize("destination", ["Prod Testing", "Prod Tested", "Pending Verification", "Done"])
def test_post_deploy_moves_traverse_prod_testing(monkeypatch, tmp_path, destination):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy")
    result = jc.do_transition({"key": "YOBO-7", "status": destination})
    expected = SEQUENCE[SEQUENCE.index("Prod Testing"):SEQUENCE.index(destination) + 1]
    assert result == {"ok": True, "now": destination, "path": expected}
    assert state["moves"] == expected
    assert state["assignments"] == []


def test_missing_step_after_prod_testing_reports_partial_progress(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy", stop_at="Prod Testing")
    result = jc.do_transition({"key": "YOBO-7", "status": "Pending Verification"})
    assert result["ok"] is False
    assert result["now"] == "Prod Testing"
    assert result["path"] == state["moves"] == ["Prod Testing"]
    assert "no safe forward transition path" in result["error"]


@pytest.mark.parametrize("denied", ["Prod Testing", "Prod Tested"])
def test_denied_production_step_stops_at_verified_status(monkeypatch, tmp_path, denied):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy")
    post = jc.SESSION.post

    def deny(url, json, timeout):
        if SEQUENCE[int(json["transition"]["id"])] == denied:
            return type("Response", (), {"status_code": 403, "text": "Permission denied"})()
        return post(url, json, timeout)

    monkeypatch.setattr(jc.SESSION, "post", deny)
    result = jc.do_transition({"key": "YOBO-7", "status": "Pending Verification"})
    assert result["ok"] is False
    assert "Permission denied" in result["error"]
    expected = [] if denied == "Prod Testing" else ["Prod Testing"]
    assert state["moves"] == result["path"] == expected
    assert result["now"] == (expected[-1] if expected else "Ready for Deploy")


def test_unchanged_prod_testing_transition_does_not_advance(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy", unchanged=True)
    result = jc.do_transition({"key": "YOBO-7", "status": "Prod Tested"})
    assert result["ok"] is False
    assert result["now"] == "Ready for Deploy"
    assert result["path"] == []
    assert state["moves"] == ["Prod Testing"]


def test_older_workflow_without_prod_testing_still_reaches_destination(monkeypatch, tmp_path):
    import sys
    monkeypatch.setattr(sys.modules[__name__], "SEQUENCE", [s for s in SEQUENCE if s != "Prod Testing"])
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy")
    result = jc.do_transition({"key": "YOBO-7", "status": "Pending Verification"})
    assert result == {"ok": True, "now": "Pending Verification", "path": ["Prod Tested", "Pending Verification"]}
    assert state["moves"] == result["path"]


def test_released_version_moves_through_prod_testing_and_preserves_review_rows(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Deploy")
    review = [{"key": "YOBO-8", "status": "Prod Testing"}]
    monkeypatch.setattr(jc, "version_release_preview", lambda payload: {
        "ok": True, "version": "Example 1.0", "ready": [{"key": "YOBO-7", "status": "Ready for Deploy"}],
        "review": review, "counts": {"total": 2, "ready": 1, "review": 1}})
    result = jc.do_version_rfd_to_pv({"name": "Example 1.0"})
    assert result["ok"] is True
    assert result["updated"] == [{"key": "YOBO-7", "status": "Pending Verification"}]
    assert result["review"] == review
    assert state["moves"] == ["Prod Testing", "Prod Tested", "Pending Verification"]


def test_stalled_path_reports_actual_partial_progress(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, stop_at="Ready for Code Review")
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert result["now"] == "Ready for Code Review"
    assert result["path"] == SEQUENCE[1:5]
    assert state["moves"] == result["path"]
    assert "Blocked" in result["error"]


def test_success_response_without_status_change_stops_immediately(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, unchanged=True)
    result = jc.do_transition({"key": "YOBO-7", "status": "Prod Tested"})
    assert result["ok"] is False
    assert result["now"] == "New"
    assert result["path"] == []
    assert state["moves"] == ["Ready for Dev"]
    assert "still in New" in result["error"]


def test_unavailable_forward_move_never_blocks_or_cancels_issue(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev", stop_at="Ready for Dev")
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert result["now"] == "Ready for Dev"
    assert state["moves"] == []


def test_next_step_uses_earliest_forward_option_and_never_moves_back():
    menu = [{"id": s, "to": {"name": s}} for s in
            ["Assigned", "Ready for Deploy", "Ready for Test", "Under Testing"]]
    step = jc._next_forward_transition(menu, "Prod Tested", {"in progress"})
    assert step["to"]["name"] == "Ready for Test"


def test_verification_failure_does_not_continue_transitions(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path)
    read = jc.api_get

    def failing_get(path):
        if state["moves"] and path.endswith("?fields=status"):
            raise RuntimeError("Status read unavailable")
        return read(path)

    monkeypatch.setattr(jc, "api_get", failing_get)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert "could not be verified" in result["error"]
    assert state["moves"] == ["Ready for Dev"]


def test_menu_read_failure_reports_last_verified_status(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path)
    read = jc.api_get

    def failing_get(path):
        if state["moves"] and path.endswith("/transitions"):
            raise RuntimeError("Menu unavailable")
        return read(path)

    monkeypatch.setattr(jc, "api_get", failing_get)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert result["now"] == "Ready for Dev"
    assert result["path"] == ["Ready for Dev"]
    assert "could not be loaded" in result["error"]
    assert state["moves"] == ["Ready for Dev"]


@pytest.mark.parametrize("destination", ["Assigned", "Ready for Deploy", "Prod Tested", "Pending Verification"])
@pytest.mark.parametrize("original", ["stanley.ma", None])
def test_lynn_pickup_restores_original_assignment(monkeypatch, tmp_path, destination, original):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee=original, pickup_requires_actor=True)
    result = jc.do_transition({"key": "YOBO-7", "status": destination})
    assert result["ok"] is True
    assert result["now"] == destination
    assert state["assignments"] == ["lynn.li", original]
    assert state["assignee"] == original
    assert state["moves"] == SEQUENCE[2:SEQUENCE.index(destination) + 1]


def test_other_account_never_changes_assignment_for_pickup(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True, actor="other.user")
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert "only for Lynn" in result["error"]
    assert state["assignments"] == []
    assert state["moves"] == []


def test_hidden_pickup_after_assignment_restores_owner(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev", stop_at="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert state["assignments"] == ["lynn.li", "stanley.ma"]
    assert state["moves"] == []
    assert state["assignee"] == "stanley.ma"


def test_failed_pickup_restores_owner(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True)
    monkeypatch.setattr(jc.SESSION, "post", lambda *a, **kw:
                        type("Response", (), {"status_code": 400, "text": "Pickup rejected"})())
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert state["assignments"] == ["lynn.li", "stanley.ma"]
    assert state["status"] == "Ready for Dev"


def test_external_edit_before_next_step_stops_move(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path)
    read = jc.api_get
    snapshot_reads = []

    def edited_get(path):
        if path.endswith("?fields=status,assignee,updated"):
            snapshot_reads.append(path)
            if len(snapshot_reads) == 2:
                state["updated"] += 1
        return read(path)

    monkeypatch.setattr(jc, "api_get", edited_get)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert "changed while" in result["error"]
    assert state["moves"] == []


def test_other_user_reassignment_is_preserved_during_pickup(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True)
    post = jc.SESSION.post

    def edited_post(*args, **kwargs):
        response = post(*args, **kwargs)
        state["assignee"] = "other.user"
        state["updated"] += 1
        return response

    monkeypatch.setattr(jc.SESSION, "post", edited_post)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert state["assignee"] == "other.user"
    assert state["assignments"] == ["lynn.li"]
    assert state["moves"] == ["Assigned"]
    assert "could not be restored safely" in result["error"]


def test_second_local_move_is_rejected(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path)
    lock = jc._STATUS_LOCKS.setdefault("YOBO-7", __import__("threading").Lock())
    assert lock.acquire(blocking=False)
    try:
        result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
        assert result["ok"] is False
        assert "already running" in result["error"]
        assert state["moves"] == []
    finally:
        lock.release()


def test_restore_failure_stops_before_more_status_moves(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True)
    put = jc.api_put

    def failing_put(path, body):
        if body["fields"]["assignee"] == {"name": "stanley.ma"}:
            raise RuntimeError("Assignment restoration unavailable")
        return put(path, body)

    monkeypatch.setattr(jc, "api_put", failing_put)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert result["now"] == "Assigned"
    assert "could not be restored safely" in result["error"]
    assert state["moves"] == ["Assigned"]


def test_lost_assignment_response_is_reconciled_and_restored(monkeypatch, tmp_path):
    state = fake_workflow(monkeypatch, tmp_path, initial="Ready for Dev",
                          original_assignee="stanley.ma", pickup_requires_actor=True)
    put = jc.api_put

    def lost_response(path, body):
        response = put(path, body)
        if body["fields"]["assignee"] == {"name": "lynn.li"}:
            raise RuntimeError("Lost write response")
        return response

    monkeypatch.setattr(jc, "api_put", lost_response)
    result = jc.do_transition({"key": "YOBO-7", "status": "Ready for Deploy"})
    assert result["ok"] is False
    assert state["assignee"] == "stanley.ma"
    assert state["assignments"] == ["lynn.li", "stanley.ma"]
    assert state["moves"] == []
