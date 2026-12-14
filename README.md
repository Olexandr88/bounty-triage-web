# Bug Bounty Triage: web frontend

Single-page frontend for the Bug Bounty Triage Intelligent Contract on GenLayer Studionet. No wallet needed.

- **Live demo:** https://roaring-alpaca-835bb7.netlify.app
- **Contract source:** https://github.com/Olexandr88/bounty-triage-contract
- **Contract on Studionet:** https://explorer-studio.genlayer.com/address/0x289Dde0728D80718e365C2C09Ee7C99b4e0F6E4C

## What it does

A reporter submits a vulnerability report with an evidence URL. The maintainer replies. GenLayer validators fetch the evidence and reach consensus on a severity verdict (CONFIRMED_CRITICAL, HIGH, LOW, FALSE_POSITIVE or NEEDS_EVIDENCE) with a written rationale. Either side can appeal once. When both waive the appeal, the report is FINALIZED.

## Verified end to end on Studionet

Report #1: submitted, maintainer responded, validators adjudicated (NEEDS_EVIDENCE, with rationale), both sides waived appeal, FINALIZED. All transactions were ACCEPTED.

Payouts are accounting-only in this version.
