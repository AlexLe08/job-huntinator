# 0001: Recruiter alert as a 1-minute Apps Script poll

- **Status:** Proposed
- **Date:** 2026-12-27

## Context

Alex wants an alert within about a minute when a recruiter emails his job-search Gmail, and later a ready reply draft.
His hourly Claude routine "Recruiter email watch" already labels recruiter mail and saves drafts, but an hour is too slow.

## Options considered

1. Apps Script, time-driven trigger every minute, reading Gmail history since the last run.
2. Option 1, with Claude writing drafts through a Claude Code routine's API trigger.
3. Gmail push (Pub/Sub) to a receiver such as the Oracle VM bot, with a polling backup.

## Decision

Option 1 first, built in small PRs starting with a log-only script (`apps-script/recruiter-alert/`).

## Why

_Alex to write._

## Consequences

_Alex to write._
