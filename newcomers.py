#!/usr/bin/env python3
"""Who on the next Futsal IJburg Meetup event is coming for the first time.

Reads the going list and the waitlist of the next Meetup event, including
Meetup's isFirstEvent flag per RSVP (shown as "First event" on Meetup), and
renders a ready-to-send email.

    python3 newcomers.py --json      # data + subject/html/text for the email
"""

from __future__ import annotations

import argparse
from datetime import date as Date, datetime
from html import escape
import json
from pathlib import Path
import sys
from typing import Any

import scrape_meetup as meetup
from make_teams import TeamError, nice_date, normalize, parse_match_file
from sunday_check import DEFAULT_TARGET, same_person

HERE = Path(__file__).resolve().parent
MATCHES = HERE / "matches.txt"
PROFILE_URL = "https://www.meetup.com/members/{}/"

QUERY = """
query Newcomers($eventId: ID!, $first: Int, $after: String, $filter: RsvpFilter) {
  event(id: $eventId) {
    id
    rsvps(first: $first, after: $after, filter: $filter) {
      edges { node { %s member { id name } } }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def fetch(event_id: str, statuses: tuple[str, ...], with_flag: bool) -> list[dict[str, Any]]:
    endpoint = meetup.graphql_url(meetup.DEFAULT_EVENTS_URL)
    people: list[dict[str, Any]] = []
    seen: set[str] = set()
    after: str | None = None
    while True:
        payload = {
            "operationName": "Newcomers",
            "query": QUERY % ("isFirstEvent" if with_flag else ""),
            "variables": {"eventId": event_id, "first": meetup.RSVPS_PER_PAGE,
                          "after": after, "filter": {"rsvpStatus": list(statuses)}},
        }
        result = meetup.request_json(endpoint, payload)
        if result.get("errors"):
            msg = "; ".join(e.get("message", "Unknown error") for e in result["errors"])
            raise meetup.ScrapeError(f"Meetup GraphQL error: {msg}")
        try:
            rsvps = result["data"]["event"]["rsvps"]
            for edge in rsvps["edges"]:
                node = edge["node"]
                member_id = str(node["member"]["id"])
                name = node["member"]["name"].strip()
                if name and member_id not in seen:
                    seen.add(member_id)
                    people.append({"name": name, "member_id": member_id,
                                   "first_event": node.get("isFirstEvent") if with_flag else None})
            info = rsvps["pageInfo"]
        except (KeyError, TypeError, AttributeError) as error:
            raise meetup.ScrapeError("Meetup returned an unexpected RSVP response") from error
        if not info["hasNextPage"]:
            return people
        after = info.get("endCursor")
        if not after:
            raise meetup.ScrapeError("Meetup indicated another RSVP page but returned no cursor")


def known_players(matches_text: str) -> list[str]:
    matches, _ = parse_match_file(matches_text)
    return [normalize(n) for m in matches for t in m.teams for n in t.players]


def check() -> dict[str, Any]:
    event = meetup.discover_next_event(meetup.DEFAULT_EVENTS_URL)
    day = datetime.fromisoformat(event["dateTime"].replace("Z", "+00:00")).date().isoformat()
    if day < Date.today().isoformat():  # discover_next_event falls back to the last past event
        raise meetup.ScrapeError(f"No upcoming Meetup event yet (the latest was {day}).")
    event_id = str(event["id"])
    limit = event.get("maxTickets") or DEFAULT_TARGET

    flag_error = None
    try:
        going = fetch(event_id, ("YES", "ATTENDED"), True)
        waitlist = fetch(event_id, ("WAITLIST",), True)
    except meetup.ScrapeError as error:  # flag not available: fall back to names only
        flag_error = str(error)
        going = fetch(event_id, ("YES", "ATTENDED"), False)
        waitlist = fetch(event_id, ("WAITLIST",), False)
    everyone = going + waitlist
    flag_available = flag_error is None and all(p["first_event"] is not None for p in everyone)
    if flag_error is None and not flag_available:
        flag_error = "Meetup returned no isFirstEvent value for some players."

    known = known_players(MATCHES.read_text(encoding="utf-8")) if MATCHES.is_file() else []
    for where, people in (("going", going), ("waitlist", waitlist)):
        for i, p in enumerate(people, 1):
            p["list"], p["position"] = where, i
            p["played_before"] = any(same_person(normalize(p["name"]), k) for k in known)
            p["profile_url"] = PROFILE_URL.format(p["member_id"])
            p["new"] = bool(p["first_event"]) if flag_available else not p["played_before"]

    return {
        "date": day,
        "date_label": nice_date(day),
        "event_url": event.get("eventUrl") or meetup.DEFAULT_EVENTS_URL,
        "target": limit,
        "going": going,
        "going_count": len(going),
        "waitlist": waitlist,
        "waitlist_count": len(waitlist),
        "newcomers": [p for p in everyone if p["new"]],
        "newcomer_count": sum(p["new"] for p in everyone),
        "flag_available": flag_available,
        "flag_error": flag_error,
    }


# ---------- email ----------

FONT = "font-family:Arial,Helvetica,sans-serif;color:#1a1a1a"


def card(inner: str, bg: str = "#ffffff", extra: str = "border:1px solid #e5e7eb;") -> str:
    return (f'<tr><td style="padding:0 0 12px"><table role="presentation" width="100%" cellpadding="0" '
            f'cellspacing="0" border="0"><tr><td bgcolor="{bg}" style="background-color:{bg};{extra}'
            f'border-radius:10px;padding:16px;{FONT};font-size:16px;line-height:1.45">{inner}'
            f'</td></tr></table></td></tr>')


def pill() -> str:
    return ('<span style="display:inline-block;background-color:#fde68a;color:#7c2d12;font-size:11px;'
            'font-weight:bold;padding:2px 6px;border-radius:4px;margin-left:6px">FIRST EVENT</span>')


def grey(text: str) -> str:
    return f'<div style="color:#6b7280;font-size:13px">{text}</div>'


def where_text(p: dict[str, Any], r: dict[str, Any]) -> str:
    if p["list"] == "going":
        return f"Signed up (spot {p['position']} of {r['target']})"
    return f"On the waitlist (#{p['position']})"


def render(r: dict[str, Any], test: bool = False) -> dict[str, str]:
    n, label = r["newcomer_count"], r["date_label"]
    word = "first-timer" if n == 1 else "first-timers"
    subject = (f"Futsal {label}: {n} {word} to contact" if n else f"Futsal {label}: no first-timers")
    if test:
        subject = "[TEST] " + subject

    rows = []
    if n:
        rows.append(card(
            f'<div style="font-size:22px;font-weight:bold">{n} {word} for {escape(label)}</div>'
            '<div style="margin-top:6px">Get in touch before Wednesday: check that they are really '
            'coming and find out what level they play.</div>',
            "#fff4e0", "border-left:5px solid #f59e0b;"))
        items = []
        for p in r["newcomers"]:
            note = ""
            if r["flag_available"] and p["played_before"]:
                note = grey("<i>This name also appears in past matches - maybe a new Meetup account.</i>")
            items.append(
                f'<div style="padding:8px 0;border-bottom:1px solid #e5e7eb">'
                f'<b>{escape(p["name"])}</b>{grey(where_text(p, r))}{note}'
                f'<a href="{escape(p["profile_url"])}" style="color:#1565c0;text-decoration:underline;'
                f'font-size:14px">Meetup profile</a></div>')
        rows.append(card('<div style="font-weight:bold;font-size:18px;margin-bottom:4px">First-timers</div>'
                         + "".join(items)))
    else:
        rows.append(card(
            f'<div style="font-size:22px;font-weight:bold">No first-timers for {escape(label)}</div>'
            '<div style="margin-top:6px">Everyone signed up or on the waitlist has been to an event '
            'before. Nothing to do.</div>',
            "#e8f5e9", "border-left:5px solid #2e7d32;"))

    if not r["flag_available"]:
        rows.append(card(
            "Meetup did not return its First event flag, so this check used names that do not appear "
            "in matches.txt instead. Double-check on Meetup." + grey(escape(r["flag_error"] or "")),
            "#fff4e0", "border-left:5px solid #f59e0b;"))

    def names(people: list[dict[str, Any]]) -> str:
        if not people:
            return '<div style="color:#6b7280">nobody</div>'
        return "".join(f'<div>{i}. {escape(p["name"])}{pill() if p["new"] else ""}</div>'
                       for i, p in enumerate(people, 1))

    rows.append(card(
        f'<div style="font-weight:bold;font-size:18px">Signed up ({r["going_count"]}/{r["target"]})</div>'
        f'{names(r["going"])}'
        f'<div style="font-weight:bold;font-size:18px;margin-top:12px">Waitlist ({r["waitlist_count"]})</div>'
        f'{names(r["waitlist"])}'
        f'<div style="margin-top:14px"><a href="{escape(r["event_url"])}" style="color:#1565c0;'
        f'text-decoration:underline">Open the Meetup event</a></div>'))
    rows.append(f'<tr><td style="{FONT};color:#6b7280;font-size:12px;padding:4px 4px 0">'
                'Weekly newcomer check for IJburg futsal, sent on Monday.</td></tr>')

    html = ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            '<tr><td bgcolor="#f4f5f7" style="background-color:#f4f5f7;padding:16px">'
            '<table role="presentation" align="center" width="100%" cellpadding="0" cellspacing="0" '
            'border="0" style="max-width:560px;margin:0 auto">' + "".join(rows)
            + '</table></td></tr></table>')

    lines = [subject.replace("[TEST] ", ""), ""]
    if n:
        lines.append("Get in touch before Wednesday: check they are really coming and what level they play.")
        for p in r["newcomers"]:
            lines.append(f"- {p['name']}: {where_text(p, r)} - {p['profile_url']}")
    else:
        lines.append("Everyone signed up or on the waitlist has been to an event before.")
    if not r["flag_available"]:
        lines += ["", "Note: Meetup did not return its First event flag; used names not in matches.txt instead."]
    lines += ["", f"Signed up ({r['going_count']}/{r['target']}):"]
    lines += [f"{i}. {p['name']}{' (first event)' if p['new'] else ''}" for i, p in enumerate(r["going"], 1)]
    lines += ["", f"Waitlist ({r['waitlist_count']}):"]
    lines += [f"{i}. {p['name']}{' (first event)' if p['new'] else ''}"
              for i, p in enumerate(r["waitlist"], 1)] or ["nobody"]
    lines += ["", f"Meetup: {r['event_url']}"]
    return {"subject": subject, "html": html, "text": "\n".join(lines)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List first-timers for the next futsal game.")
    parser.add_argument("--json", action="store_true", help="machine-readable output incl. the email")
    parser.add_argument("--test", action="store_true", help="prefix the email subject with [TEST]")
    args = parser.parse_args(argv)
    try:
        result = check()
    except (meetup.ScrapeError, TeamError, OSError, KeyError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    result["email"] = render(result, args.test)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["email"]["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
