# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *
from dataclasses import dataclass
import datetime
import json
import typing

# Payout in basis points, derived only from the verdict (no tolerance window).
VERDICT_BPS = {
    "CONFIRMED_CRITICAL": 10000,
    "CONFIRMED_HIGH": 5000,
    "CONFIRMED_LOW": 1000,
    "FALSE_POSITIVE": 0,
    "NEEDS_EVIDENCE": 0,
}

SUBMITTED = "SUBMITTED"
RESPONDED = "RESPONDED"
ADJUDICATED = "ADJUDICATED"
FINALIZED = "FINALIZED"

# Lifecycle timing (seconds). The maintainer gets a response window; after a
# verdict both parties get an appeal window. A silent party cannot block either.
RESPONSE_WINDOW_SECONDS = 7 * 24 * 3600
APPEAL_WINDOW_SECONDS = 3 * 24 * 3600

RUBRIC = """You are a bug-bounty triage judge. Decide ONE verdict:
CONFIRMED_CRITICAL: concrete exploit path, loss of funds or full takeover, reproducible.
CONFIRMED_HIGH: concrete exploit path, significant impact, preconditions realistic.
CONFIRMED_LOW: real defect, limited impact or hard preconditions.
FALSE_POSITIVE: claim contradicted by code/evidence or maintainer response.
NEEDS_EVIDENCE: no reproduction or the evidence cannot be verified.
Rules: unverified claims are never CONFIRMED. Prefer NEEDS_EVIDENCE over guessing.
Reply with JSON only: {"verdict": "<ONE OF THE FIVE>", "rationale": "<max 300 chars>"}"""


def _addr(value) -> Address:
    """Accept an Address (on-chain), an int (Studio UI) or raw bytes (tests)."""
    if isinstance(value, Address):
        return value
    if isinstance(value, int):
        return Address(value.to_bytes(20, "big"))
    return Address(value)


def _sender() -> Address:
    """Normalise the caller: raw bytes in direct-mode tests, Address on-chain."""
    return _addr(gl.message.sender_address)


def _now() -> int:
    """Transaction time in whole seconds (UTC); follows vm.warp() in Direct Mode."""
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp())


@allow_storage
@dataclass
class Report:
    reporter: Address
    maintainer: Address
    project: str
    evidence_url: str
    summary: str
    bounty: u256
    status: str
    response: str
    verdict: str
    rationale: str
    payout: u256
    appealed: bool
    response_deadline: u256
    appeal_deadline: u256
    reporter_waived: bool
    maintainer_waived: bool


class BountyTriage(gl.Contract):
    next_id: u256
    reports: TreeMap[u256, Report]

    def __init__(self):
        self.next_id = 0

    @gl.public.write
    def submit_report(
        self, maintainer: Address, project: str, evidence_url: str,
        summary: str, bounty: int,
    ) -> int:
        sender = _sender()
        maint = _addr(maintainer)
        if maint == sender:
            raise gl.vm.UserError("maintainer must differ")
        # Monotonic counter id: no string-concatenated keys, no collisions.
        rid = self.next_id
        self.next_id = rid + 1
        self.reports[rid] = Report(
            reporter=sender,
            maintainer=maint,
            project=project,
            evidence_url=evidence_url,
            summary=summary,
            bounty=bounty,
            status=SUBMITTED,
            response="",
            verdict="",
            rationale="",
            payout=0,
            appealed=False,
            response_deadline=_now() + RESPONSE_WINDOW_SECONDS,
            appeal_deadline=0,
            reporter_waived=False,
            maintainer_waived=False,
        )
        return rid

    @gl.public.write
    def respond(self, report_id: int, response: str) -> None:
        r = self._get(report_id)
        if _sender() != r.maintainer:
            raise gl.vm.UserError("only maintainer")
        if r.status != SUBMITTED:
            raise gl.vm.UserError("bad state")
        r.response = response
        r.status = RESPONDED

    @gl.public.write
    def adjudicate(self, report_id: int) -> None:
        r = self._get(report_id)
        if r.status == SUBMITTED:
            # No response yet: only allowed once the response window has passed.
            if _now() < r.response_deadline:
                raise gl.vm.UserError("response window open")
        elif r.status != RESPONDED:
            raise gl.vm.UserError("bad state")
        self._run_judgement(r, "")
        r.appeal_deadline = _now() + APPEAL_WINDOW_SECONDS
        r.status = ADJUDICATED

    @gl.public.write
    def appeal(self, report_id: int, reason: str) -> None:
        r = self._get(report_id)
        sender = _sender()
        if sender != r.reporter and sender != r.maintainer:
            raise gl.vm.UserError("not a party")
        if r.status != ADJUDICATED or r.appealed:
            raise gl.vm.UserError("bad state")
        # A party that waived its appeal has surrendered it for good.
        if sender == r.reporter and r.reporter_waived:
            raise gl.vm.UserError("appeal waived")
        if sender == r.maintainer and r.maintainer_waived:
            raise gl.vm.UserError("appeal waived")
        if _now() > r.appeal_deadline:
            raise gl.vm.UserError("appeal window closed")
        r.appealed = True
        self._run_judgement(r, reason)
        r.status = FINALIZED  # one appeal only, result is final

    @gl.public.write
    def waive_appeal(self, report_id: int) -> None:
        """A party gives up its appeal. When both do, the report is finalized."""
        r = self._get(report_id)
        sender = _sender()
        if sender != r.reporter and sender != r.maintainer:
            raise gl.vm.UserError("not a party")
        if r.status != ADJUDICATED:
            raise gl.vm.UserError("bad state")
        if sender == r.reporter:
            r.reporter_waived = True
        else:
            r.maintainer_waived = True
        if r.reporter_waived and r.maintainer_waived:
            r.status = FINALIZED

    @gl.public.write
    def finalize(self, report_id: int) -> None:
        """Anyone may finalize, but only after the appeal window has passed."""
        r = self._get(report_id)
        if r.status != ADJUDICATED:
            raise gl.vm.UserError("bad state")
        if _now() <= r.appeal_deadline:
            raise gl.vm.UserError("appeal window open")
        r.status = FINALIZED

    @gl.public.view
    def get_report(self, report_id: int) -> typing.Any:
        r = self._get(report_id)
        return {
            "project": r.project,
            "status": r.status,
            "verdict": r.verdict,
            "rationale": r.rationale,
            "payout": r.payout,
            "appealed": r.appealed,
            "response_deadline": r.response_deadline,
            "appeal_deadline": r.appeal_deadline,
        }

    def _get(self, report_id: int) -> Report:
        if report_id not in self.reports:
            raise gl.vm.UserError("unknown report")
        return self.reports[report_id]

    def _run_judgement(self, r: Report, appeal_reason: str) -> None:
        # Copy storage into locals: storage is not readable inside nondet blocks.
        url, summary, response = r.evidence_url, r.summary, r.response
        bounty = r.bounty

        def leader_fn() -> dict:
            try:
                evidence = gl.nondet.web.render(url, mode="text")[:6000]
            except Exception:
                evidence = "(evidence URL could not be fetched)"
            prompt = (
                f"{RUBRIC}\n\nREPORT:\n{summary}\n\nEVIDENCE:\n{evidence}\n\n"
                f"MAINTAINER RESPONSE:\n{response or '(none)'}\n\n"
                f"APPEAL REASON:\n{appeal_reason or '(none)'}\n"
            )
            raw = gl.nondet.exec_prompt(prompt)
            return _parse(raw)

        def validator_fn(leader_result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            try:
                mine = leader_fn()
            except Exception:
                return False
            # Compare ONLY the enum verdict. Rationale is never compared.
            return mine["verdict"] == leader_result.calldata["verdict"]

        result = gl.vm.run_nondet(leader_fn, validator_fn)
        r.verdict = result["verdict"]
        r.rationale = result["rationale"]
        r.payout = bounty * VERDICT_BPS[r.verdict] // 10000
        # TODO: real fund transfer; accounting-only until escrow is added.


def _parse(raw: str) -> dict:
    text = raw.strip().replace("```json", "").replace("```", "").strip()
    try:
        data = json.loads(text)
        verdict = str(data.get("verdict", ""))
        rationale = str(data.get("rationale", ""))[:300]
    except Exception:
        verdict, rationale = "NEEDS_EVIDENCE", "unparseable model output"
    if verdict not in VERDICT_BPS:
        verdict = "NEEDS_EVIDENCE"
    return {"verdict": verdict, "rationale": rationale}