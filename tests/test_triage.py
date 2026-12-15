"""Direct-mode tests for the bug-bounty triage contract.

No network or Docker needed: the LLM is mocked via direct_vm.mock_llm and
time is controlled via direct_vm.warp. Each test uses a unique marker in the
report text so the mock matches only that test's prompt.
"""
import json

CONTRACT = "contracts/bounty_triage.py"
EVIDENCE = "https://example.com/evidence"

T0 = "2026-12-01T00:00:00+00:00"
# Response window is 7 days; appeal window is 3 days.
T_RESPONSE_WINDOW_PASSED = "2026-12-09T00:00:00+00:00"  # T0 + 8 days
T_APPEAL_WINDOW_PASSED = "2026-12-05T00:00:00+00:00"    # T0 + 4 days


def verdict_json(verdict, rationale="mocked rationale"):
    body = json.dumps({"verdict": verdict, "rationale": rationale})
    return "```json\n" + body + "\n```"


def deploy(vm, direct_deploy):
    vm.warp(T0)
    return direct_deploy(CONTRACT)


def submit(contract, vm, reporter, maintainer, marker, bounty=1000):
    vm.sender = reporter
    return contract.submit_report(
        maintainer, "demo-project", EVIDENCE, f"report {marker}", bounty
    )


def respond_and_adjudicate(contract, vm, rid, maintainer, reporter):
    with vm.prank(maintainer):
        contract.respond(rid, "Acknowledged, looking into it")
    vm.sender = reporter
    contract.adjudicate(rid)


# ---------------------------------------------------------------- payouts --

def test_confirmed_critical_pays_full_bounty(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-critical")
    direct_vm.mock_llm("case-critical", verdict_json("CONFIRMED_CRITICAL"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    r = c.get_report(rid)
    assert r["status"] == "ADJUDICATED"
    assert r["verdict"] == "CONFIRMED_CRITICAL"
    assert r["payout"] == 1000


def test_false_positive_pays_nothing(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-falsepos")
    direct_vm.mock_llm("case-falsepos", verdict_json("FALSE_POSITIVE"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    r = c.get_report(rid)
    assert r["verdict"] == "FALSE_POSITIVE"
    assert r["payout"] == 0


def test_garbage_model_output_falls_back_to_needs_evidence(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-garbage")
    direct_vm.mock_llm("case-garbage", "this is not json at all")
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    r = c.get_report(rid)
    assert r["verdict"] == "NEEDS_EVIDENCE"
    assert r["payout"] == 0


def test_unknown_verdict_is_never_paid(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-unknown")
    direct_vm.mock_llm("case-unknown", verdict_json("PAY_EVERYTHING"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    r = c.get_report(rid)
    assert r["verdict"] == "NEEDS_EVIDENCE"
    assert r["payout"] == 0


# ---------------------------------------------------------------- appeals --

def test_appeal_can_change_verdict_and_is_final(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-appeal")

    direct_vm.mock_llm("case-appeal", verdict_json("NEEDS_EVIDENCE"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)
    assert c.get_report(rid)["verdict"] == "NEEDS_EVIDENCE"
    assert c.get_report(rid)["payout"] == 0

    direct_vm.clear_mocks()
    direct_vm.mock_llm("case-appeal", verdict_json("CONFIRMED_LOW"))
    direct_vm.sender = direct_alice
    c.appeal(rid, "Added a full reproduction")

    r = c.get_report(rid)
    assert r["status"] == "FINALIZED"
    assert r["appealed"] is True
    assert r["verdict"] == "CONFIRMED_LOW"
    assert r["payout"] == 100  # 10% of 1000

    with direct_vm.expect_revert("bad state"):
        c.appeal(rid, "Second appeal must be rejected")


# ----------------------------------------------------------- access control --

def test_only_maintainer_can_respond(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-auth")
    with direct_vm.expect_revert("only maintainer"):
        c.respond(rid, "I am the reporter, not the maintainer")


def test_stranger_cannot_appeal(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-stranger")
    direct_vm.mock_llm("case-stranger", verdict_json("CONFIRMED_HIGH"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.sender = direct_charlie
    with direct_vm.expect_revert("not a party"):
        c.appeal(rid, "I have nothing to do with this report")


def test_reporter_cannot_be_own_maintainer(
    direct_vm, direct_deploy, direct_alice
):
    c = deploy(direct_vm, direct_deploy)
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("maintainer must differ"):
        c.submit_report(direct_alice, "demo-project", EVIDENCE, "report self", 1000)


def test_report_ids_are_unique_and_sequential(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    first = submit(c, direct_vm, direct_alice, direct_bob, "case-id-a")
    second = submit(c, direct_vm, direct_alice, direct_bob, "case-id-b")
    assert (first, second) == (0, 1)


# ------------------------- steward race 1: adjudicate before maintainer can respond --

def test_adjudicate_before_maintainer_responds_fails(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-early")
    direct_vm.mock_llm("case-early", verdict_json("CONFIRMED_CRITICAL"))

    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("response window open"):
        c.adjudicate(rid)
    assert c.get_report(rid)["status"] == "SUBMITTED"


def test_silent_maintainer_cannot_block_adjudication(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-silent")
    direct_vm.mock_llm("case-silent", verdict_json("CONFIRMED_HIGH"))

    direct_vm.warp(T_RESPONSE_WINDOW_PASSED)
    direct_vm.sender = direct_alice
    c.adjudicate(rid)

    r = c.get_report(rid)
    assert r["status"] == "ADJUDICATED"
    assert r["verdict"] == "CONFIRMED_HIGH"


# ---------------- steward race 2: one party finalizing away the other's appeal --

def test_single_party_cannot_finalize_and_other_can_still_appeal(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-race")
    direct_vm.mock_llm("case-race", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("appeal window open"):
        c.finalize(rid)

    direct_vm.sender = direct_bob
    c.appeal(rid, "I disagree with the verdict")
    r = c.get_report(rid)
    assert r["appealed"] is True
    assert r["status"] == "FINALIZED"


def test_both_parties_waiving_finalizes_early(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-waive")
    direct_vm.mock_llm("case-waive", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.sender = direct_alice
    c.waive_appeal(rid)
    assert c.get_report(rid)["status"] == "ADJUDICATED"  # one waiver is not enough

    direct_vm.sender = direct_bob
    c.waive_appeal(rid)
    assert c.get_report(rid)["status"] == "FINALIZED"

    with direct_vm.expect_revert("bad state"):
        c.appeal(rid, "too late, both waived")


def test_anyone_can_finalize_after_appeal_window(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-expire")
    direct_vm.mock_llm("case-expire", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.warp(T_APPEAL_WINDOW_PASSED)
    direct_vm.sender = direct_charlie  # silent parties cannot block resolution
    c.finalize(rid)
    assert c.get_report(rid)["status"] == "FINALIZED"


def test_appeal_after_window_fails(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-late")
    direct_vm.mock_llm("case-late", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.warp(T_APPEAL_WINDOW_PASSED)
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("appeal window closed"):
        c.appeal(rid, "I forgot")


def test_party_that_waived_cannot_appeal_afterwards(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    """A waiver is final: it cannot be used to finalize away the other side's appeal."""
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-waive-then-appeal")
    direct_vm.mock_llm("case-waive-then-appeal", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.sender = direct_alice
    c.waive_appeal(rid)

    with direct_vm.expect_revert("appeal waived"):
        c.appeal(rid, "I changed my mind")
    r = c.get_report(rid)
    assert r["status"] == "ADJUDICATED"
    assert r["appealed"] is False

    # The other party keeps its right to appeal.
    direct_vm.sender = direct_bob
    c.appeal(rid, "I disagree with the verdict")
    assert c.get_report(rid)["status"] == "FINALIZED"


def test_maintainer_that_waived_cannot_appeal_afterwards(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    c = deploy(direct_vm, direct_deploy)
    rid = submit(c, direct_vm, direct_alice, direct_bob, "case-waive-maint")
    direct_vm.mock_llm("case-waive-maint", verdict_json("CONFIRMED_LOW"))
    respond_and_adjudicate(c, direct_vm, rid, direct_bob, direct_alice)

    direct_vm.sender = direct_bob
    c.waive_appeal(rid)
    with direct_vm.expect_revert("appeal waived"):
        c.appeal(rid, "second thoughts")
    assert c.get_report(rid)["status"] == "ADJUDICATED"
