# SPDX-License-Identifier: Apache-2.0
import hashlib
import re
from itertools import count

import pytest

from saigonos_core.tickets import (
    LIFETIME,
    ExpiredTicketError,
    InvalidTicketError,
    Tickets,
    hashed,
    zero_bits,
)

NOW = 1_800_000_000


@pytest.fixture
def clock():
    return [NOW]


@pytest.fixture
def tickets(clock):
    return Tickets("khoa-thu", bits=6, clock=lambda: clock[0])


def answer_of(ticket, bits=6, wanted=True):
    nonce = ticket.partition(".")[0]
    return next(
        str(number)
        for number in count()
        if (zero_bits(hashlib.sha256(f"{nonce}.{number}".encode()).digest()) >= bits) is wanted
    )


def test_zero_bits_are_counted_from_the_start():
    digests = [b"\xff\x00", b"\x01\xff", b"\x00\x80", b"\x00\x01", b"\x00\x00"]

    assert [zero_bits(digest) for digest in digests] == [0, 7, 8, 15, 16]


def test_right_answer_gives_the_ticket_number(tickets):
    ticket = tickets.issue("phan-anh", "phan_anh")

    nonce = tickets.check("phan-anh", "phan_anh", ticket, answer_of(ticket))

    assert re.fullmatch(r"[0-9a-f]{32}", nonce)
    assert ticket.startswith(f"{nonce}.")
    assert tickets.issue("phan-anh", "phan_anh") != ticket


def test_ticket_belongs_to_one_form_and_cannot_be_changed(tickets):
    ticket = tickets.issue("phan-anh", "phan_anh")
    nonce, expires, signature = ticket.split(".")
    answer = answer_of(ticket)
    cases = [
        ("gop-y", "phan_anh", ticket, answer),
        ("phan-anh", "gop_y", ticket, answer),
        ("phan-anh", "phan_anh", ticket, answer_of(ticket, wanted=False)),
        ("phan-anh", "phan_anh", f"{nonce}.{int(expires) + 1}.{signature}", answer),
        ("phan-anh", "phan_anh", f"{nonce}.{expires}.{'0' * 32}", answer),
        ("phan-anh", "phan_anh", "", ""),
        ("phan-anh", "phan_anh", "vé.giả.mạo", "1"),
    ]
    for app, table, given, number in cases:
        with pytest.raises(InvalidTicketError):
            tickets.check(app, table, given, number)
    with pytest.raises(InvalidTicketError):
        Tickets("khoa-khac", bits=6, clock=tickets.clock).check(
            "phan-anh", "phan_anh", ticket, answer
        )


def test_ticket_lasts_two_hours(tickets, clock):
    ticket = tickets.issue("phan-anh", "phan_anh")
    answer = answer_of(ticket)
    clock[0] = NOW + LIFETIME
    assert tickets.check("phan-anh", "phan_anh", ticket, answer)

    clock[0] += 1

    with pytest.raises(ExpiredTicketError):
        tickets.check("phan-anh", "phan_anh", ticket, answer)


def test_code_is_the_same_for_the_same_ticket_and_easy_to_type(tickets):
    code = tickets.code("a" * 32)

    assert code == tickets.code("a" * 32) != tickets.code("b" * 32)
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){2}", code)
    assert hashed(code) == hashed(code.lower().replace("-", " "))
    assert hashed("0011-AAAA-BBBB") == hashed("ooli aaaa bbbb") != hashed("0011-AAAA-BBBC")


def test_sender_hides_the_address_and_changes_each_day(tickets, clock):
    today = tickets.sender("203.0.113.7")
    assert today == tickets.sender("203.0.113.7") != tickets.sender("203.0.113.8")

    clock[0] += 24 * 3600

    assert "203" not in today
    assert tickets.sender("203.0.113.7") != today
