"""Understanding what came back: only the new part of a reply, auto-replies, bounces, and what a reply means.

Real replies quote the whole original email underneath ("On Mon ... wrote:", "> ...", Outlook's
"From: ... Sent: ..." block). The original contains our own footer with the word "unsubscribe", so a
"Yes, call me" must never be read together with the quoted part - only the text the person typed counts.
"""

from __future__ import annotations

import email
import html as htmllib
import re
from dataclasses import dataclass
from email.message import Message
from email.utils import getaddresses, parseaddr

FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "rocketmail.com", "outlook.com", "hotmail.com",
    "live.com", "msn.com", "aol.com", "icloud.com", "me.com", "mac.com", "comcast.net", "att.net", "sbcglobal.net",
    "verizon.net", "bellsouth.net", "cox.net", "charter.net", "protonmail.com", "proton.me", "gmx.com", "mail.com",
    "zoho.com", "yandex.com",
})

# a line that starts the quoted original message
_QUOTE_HEADERS = [
    re.compile(r"^\s*-{2,}\s*(original message|forwarded message)\s*-{2,}", re.I),
    re.compile(r"^\s*_{8,}\s*$"),                                         # Outlook separator line
    re.compile(r"^\s*(begin forwarded message|forwarded message)\s*:?", re.I),
    re.compile(r"^\s*(le|am|el|il|op)\s.+(a écrit|schrieb|escribió|ha scritto|schreef)\s*:\s*$", re.I),
]
_ON_WROTE = re.compile(r"^\s*on\s.+", re.I)
_WROTE_END = re.compile(r"wrote:\s*$", re.I)
_OUTLOOK_FROM = re.compile(r"^\s*\*?from:\*?\s", re.I)
_OUTLOOK_NEXT = re.compile(r"^\s*\*?(sent|date|to|subject):\*?\s", re.I)


def new_text(text: str, footer_lines: list[str] | None = None) -> str:
    """The part of a reply the person actually typed: stops at the quoted original, drops '>' lines
    and any line of our own footer (some clients quote without '>')."""
    footer = [f.strip().lower() for f in (footer_lines or []) if f and len(f.strip()) > 8]
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    for i, line in enumerate(lines):
        s = line.strip()
        if any(p.match(line) for p in _QUOTE_HEADERS):
            break
        if _ON_WROTE.match(line) and any(_WROTE_END.search(x) for x in lines[i:i + 3]):
            break                                                   # Gmail: "On Mon, ... Name <x@y> wrote:"
        if _WROTE_END.search(s) and i > 0 and re.search(r"<[^>]+@[^>]+>|@", s):
            break
        if _OUTLOOK_FROM.match(line) and any(_OUTLOOK_NEXT.match(x) for x in lines[i + 1:i + 4]):
            break                                                   # Outlook: From: / Sent: / To: / Subject:
        if s.startswith(">"):
            continue
        if footer and any(f in s.lower() for f in footer):
            continue
        out.append(line.rstrip())
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out).strip()


_HTML_QUOTE_START = re.compile(
    r"<(div|blockquote)[^>]*(gmail_quote|gmail_attr|yahoo_quoted|divRplyFwdMsg|moz-cite-prefix|"
    r"type=[\"']?cite|OutlookMessageHeader|appendonsend)[^>]*>|<hr[^>]*id=[\"']?stopSpelling|<blockquote", re.I)


def html_text(raw_html: str) -> str:
    """Visible text of an HTML reply, cut where the quoted original starts."""
    h = raw_html or ""
    m = _HTML_QUOTE_START.search(h)
    if m:
        h = h[:m.start()]
    h = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = htmllib.unescape(h)
    h = re.sub(r"[ \t\xa0]+", " ", h)
    return re.sub(r"\n\s*\n+", "\n\n", h).strip()


def _decode(part: Message) -> str:
    try:
        raw = part.get_payload(decode=True)
        if raw is None:
            return ""
        return raw.decode(part.get_content_charset() or "utf-8", "replace")
    except Exception:
        return ""


@dataclass
class Parsed:
    sender: str
    subject: str
    message_id: str | None
    in_reply_to: list[str]
    full_text: str        # everything (used for bounces, which quote the failed address)
    text: str             # only the new part
    headers: Message


def parse(raw: bytes | str, footer_lines: list[str] | None = None) -> Parsed:
    m = email.message_from_bytes(raw) if isinstance(raw, (bytes, bytearray)) else email.message_from_string(raw)
    sender = parseaddr(m.get("From", ""))[1].lower()
    plain, html_parts, everything = [], [], []
    for part in m.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        body = _decode(part)
        if ctype == "text/plain":
            plain.append(body)
        elif ctype == "text/html":
            html_parts.append(body)
        if ctype.startswith("text/") or ctype in ("message/delivery-status",):
            everything.append(body)
        elif ctype == "message/rfc822" or ctype.startswith("message/"):
            everything.append(str(part.get_payload()))
    if plain:
        text = new_text("\n".join(plain), footer_lines)
    elif html_parts:
        text = new_text(html_text("\n".join(html_parts)), footer_lines)
    else:
        text = ""
    refs = []
    for h in ("In-Reply-To", "References"):
        refs += re.findall(r"<[^<>\s]+>", m.get(h, "") or "")
    return Parsed(sender=sender, subject=str(m.get("Subject", "") or ""), message_id=(m.get("Message-ID") or "").strip() or None,
                  in_reply_to=refs, full_text="\n".join(everything), text=text, headers=m)


# ── what kind of message is it ───────────────────────────────────────
_AUTO_SUBJECT = re.compile(r"^\s*(auto(matic|matische)?[ -]?(reply|response|antwort)|out of (the )?office|ooo\b|"
                           r"away from|on vacation|on leave|abwesenheit|r[ée]ponse automatique|respuesta autom[aá]tica|"
                           r"undeliverable|delivery status|returned mail|mail delivery)", re.I)
_AUTO_BODY = re.compile(r"\b(out of (the )?office|i am (currently )?(away|out)|i('m| am) on (vacation|leave)|"
                        r"will be back (on|in)|limited access to (my )?email|auto(matic)?[ -]?reply|"
                        r"this (mailbox|inbox) is (not monitored|unattended)|thank you for (your email|contacting)[^.]{0,40}"
                        r"(we|i) will (get back|respond|reply))", re.I)


def is_auto_reply(p: Parsed) -> bool:
    h = p.headers
    auto = (h.get("Auto-Submitted") or "").strip().lower()
    if auto and auto != "no":
        return True
    if h.get("X-Autoreply") or h.get("X-Autorespond") or h.get("X-Autoresponder"):
        return True
    if (h.get("Precedence") or "").strip().lower() in ("auto_reply", "bulk", "junk", "list"):
        return True
    if _AUTO_SUBJECT.search(p.subject or ""):
        return True
    return len(p.text) < 700 and bool(_AUTO_BODY.search(p.text or ""))


def is_bounce(p: Parsed) -> bool:
    if re.match(r"^(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@", p.sender or ""):
        return True
    ctype = (p.headers.get("Content-Type") or "").lower()
    return "multipart/report" in ctype and "delivery-status" in ctype


def bounced_addresses(p: Parsed, candidates: list[str]) -> list[str]:
    """Which of our recipients a bounce talks about (Final-Recipient / addresses quoted in the text)."""
    low = (p.full_text or "").lower()
    found = [a for a in candidates if a and a.lower() in low]
    m = re.findall(r"final-recipient:\s*rfc822;\s*([^\s]+)", low)
    for a in m:
        a = a.strip("<>").lower()
        if a in (c.lower() for c in candidates) and a not in found:
            found.append(a)
    return found


# ── what does the person mean ────────────────────────────────────────
_RULES: list[tuple[str, re.Pattern]] = [
    ("unsubscribe", re.compile(r"\b(unsubscribe|remove me|take me off|stop (emailing|contacting|sending)|"
                               r"opt[- ]?out|do not (contact|email)|don'?t (contact|email) (me|us)|"
                               r"spam\b|report(ed)? (you|this))\b|^\s*stop\s*[.!]?\s*$", re.I | re.M)),
    ("not_interested", re.compile(r"\b(not interested|no thanks?|no thank you|we'?re (good|all set|fine)|"
                                  r"we are (good|all set|fine|happy with)|not looking|(do not|don'?t) need|"
                                  r"no need|already (have|has|working with)|happy with (our|my)|pass on this|"
                                  r"not at this time|not for (us|me)|please don'?t)\b", re.I)),
    ("wrong_person", re.compile(r"\b(wrong (person|email|address)|not the (right|correct) (person|contact)|"
                                r"no longer (with|works|working)|doesn'?t work here|(talk|speak|reach out) to "
                                r"(my|our|the) (owner|manager|boss|partner)|forward(ed|ing)? (this|it|your email) to|"
                                r"i'?m not the owner|you want (to talk to|my|our))\b", re.I)),
    ("later", re.compile(r"\b(not (right )?now|maybe later|(next|in a) (week|month|year|quarter|season|few)|"
                         r"busy (right now|season|at the moment)|check back|reach out (again )?(in|after|later)|"
                         r"after (the )?(holidays|new year|season|summer|winter)|circle back|follow up (in|later))\b", re.I)),
    ("interested", re.compile(r"(^\s*(yes|yeah|yep|sure|ok(ay)?|absolutely|definitely|please do)\b|"
                              r"\b(interested|send (it|me|over|the link)|go ahead|sounds (good|great|interesting)|"
                              r"let'?s (talk|chat|do it|connect)|call me|give me a (call|ring)|my (cell|number|phone) is|"
                              r"how much|what('?s| is| would be) the (price|cost)|pricing|tell me more|more info|"
                              r"set up a (call|meeting|time)|when (are|can) you|i'?d like to see|would like to see|"
                              r"love to see|show me|available (on|this|tomorrow|today)|book a)\b)", re.I | re.M)),
]


def classify(text: str) -> tuple[str, str]:
    """(category, reason) from the new text of a reply. Order matters: an unsubscribe always wins."""
    t = (text or "").strip()
    if not t:
        return "other", "empty reply"
    for cat, rx in _RULES:
        m = rx.search(t)
        if m:
            return cat, f"said \"{m.group(0).strip()[:60]}\""
    if "?" in t:
        return "question", "asked a question"
    return "other", "replied"


def free_mail(domain: str | None) -> bool:
    return (domain or "").lower() in FREE_MAIL


def domain_of(addr: str | None) -> str | None:
    return addr.rsplit("@", 1)[-1].lower() if addr and "@" in addr else None


def recipients(p: Parsed) -> list[str]:
    return [a.lower() for _, a in getaddresses(p.headers.get_all("To", []) + p.headers.get_all("Cc", [])) if a]
