# Bug Bounty Triage: contract and web app

A GenLayer Intelligent Contract that judges security reports, plus a single-page web app that talks to it on GenLayer Studionet. No wallet needed.

- **Live demo:** https://roaring-alpaca-835bb7.netlify.app
- **Contract on Studionet:** https://explorer-studio.genlayer.com/address/0x289Dde0728D80718e365C2C09Ee7C99b4e0F6E4C
- **Contract address:** `0x289Dde0728D80718e365C2C09Ee7C99b4e0F6E4C`

## What it does

A reporter submits a vulnerability report with an evidence URL. The maintainer replies. GenLayer validators fetch the evidence and agree on a severity verdict with a written rationale. Either side can appeal once. When both sides waive the appeal (or the window passes), the report is FINALIZED.

| Verdict | Payout share | Meaning |
|---|---|---|
| `CONFIRMED_CRITICAL` | 100% | Concrete exploit path, loss of funds or takeover |
| `CONFIRMED_HIGH` | 50% | Concrete exploit path, significant impact |
| `CONFIRMED_LOW` | 10% | Real defect, limited impact |
| `FALSE_POSITIVE` | 0% | Contradicted by code or maintainer response |
| `NEEDS_EVIDENCE` | 0% | Not reproducible or unverifiable |

Payouts are accounting-only in this version (no funds move).

## Lifecycle

| Step | Function | Result |
|---|---|---|
| 1 | `submit_report(maintainer, project, evidence_url, summary, bounty)` | status `SUBMITTED`, 7-day response window |
| 2 | `respond(report_id, response)` | maintainer only, status `RESPONDED` |
| 3 | `adjudicate(report_id)` | validators judge; allowed after a response or after the response window; opens a 3-day appeal window |
| 4 | `appeal(report_id, reason)` | either party, once; re-judges and finalizes |
| 5 | `waive_appeal(report_id)` | each party gives up the appeal; both waived means FINALIZED |
| 6 | `finalize(report_id)` | anyone, after the appeal window |

Consensus binds only the enum verdict. The rationale text is never compared between validators.

## Verified on Studionet

Report #1 on the live contract: submitted by Account A, maintainer response from Account B, validators adjudicated (`NEEDS_EVIDENCE`, with rationale), both sides waived the appeal, status `FINALIZED`. Every transaction was ACCEPTED.

## Repository layout

- `index.html`: the web app (genlayer-js 2.2.1, two throwaway browser accounts, automatic fee estimation and test-GEN top-up)
- `_redirects`: Netlify proxy for `/api/*` to the Studio RPC (Studio sends no CORS headers)
- `contracts/bounty_triage.py`: the contract (tested source)
- `deploy/bounty_triage_studio.py`: the Studio build, generated from the source
- `scripts/build_deploy.py`: regenerates the Studio build; `--check` fails if the two drift
- `tests/test_triage.py`: 15 Direct Mode tests
- `pytest.ini`: points gltest at contracts/ (--contracts-dir=contracts)
- `requirements.txt`: pinned Python environment used for the tests
- `pyproject.toml`: project metadata and test dependency

## Testing

Tests run in GenLayer Direct Mode (in-memory, no Studio or Docker). The LLM is mocked and time is controlled with `warp`:

```
pip install genlayer-test==0.29.2
gltest tests/ -v
python scripts/build_deploy.py --check
```

The pinned environment is in `requirements.txt` (`pip install -r requirements.txt`).

They cover payouts for each verdict, garbage and unknown model output, the one-appeal rule, access control, response and appeal windows, mutual waivers and finalization by anyone.

## Deploy

Deploy `deploy/bounty_triage_studio.py` in GenLayer Studio (no constructor arguments), put the new address into `CONTRACT` in `index.html`, then publish this folder as a static site (for example Netlify Drop).

## Related

- Original contract repository (first version, 8 tests): https://github.com/Olexandr88/bounty-triage-contract
- This repository is the self-contained version: contract, Studio build, tests and web app in one place.
