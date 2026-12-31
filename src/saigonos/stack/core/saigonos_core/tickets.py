# SPDX-License-Identifier: Apache-2.0
import base64
import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field

BITS = 16
LIFETIME = 2 * 3600
DAY = 24 * 3600
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
STANDARD = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CODE_LENGTH = 12
SPELLED = str.maketrans(STANDARD, LETTERS)
READ = str.maketrans({"O": "0", "I": "1", "L": "1", "-": None, " ": None})


class InvalidTicketError(Exception):
    pass


class ExpiredTicketError(Exception):
    pass


def zero_bits(digest: bytes) -> int:
    return len(digest) * 8 - int.from_bytes(digest).bit_length()


# Vé của một lần mở biểu mẫu. Đáp số là một số làm cho mã băm của vé kèm số đó có đủ bit 0 ở đầu
@dataclass(frozen=True)
class Tickets:
    key: str = field(repr=False)
    bits: int = BITS
    clock: Callable[[], float] = field(default=time.time, compare=False)

    def digest(self, kind: str, *parts: str) -> bytes:
        message = "\n".join((kind, *parts)).encode()
        return hmac.new(self.key.encode(), message, hashlib.sha256).digest()

    def signature(self, app: str, table: str, nonce: str, expires: str) -> str:
        return self.digest("vé", app, table, nonce, expires).hex()[:32]

    def issue(self, app: str, table: str) -> str:
        nonce, expires = secrets.token_hex(16), str(int(self.clock()) + LIFETIME)
        return f"{nonce}.{expires}.{self.signature(app, table, nonce, expires)}"

    def check(self, app: str, table: str, ticket: str, answer: str) -> str:
        nonce, _, rest = ticket.partition(".")
        expires, _, signature = rest.partition(".")
        expected = self.signature(app, table, nonce, expires)
        if not hmac.compare_digest(signature.encode(), expected.encode()):
            raise InvalidTicketError
        if self.clock() > int(expires):
            raise ExpiredTicketError
        if zero_bits(hashlib.sha256(f"{nonce}.{answer}".encode()).digest()) < self.bits:
            raise InvalidTicketError
        return nonce

    # Mã tra cứu tính từ vé, nên gửi lại cùng một vé nhận đúng mã cũ
    def code(self, nonce: str) -> str:
        spelled = base64.b32encode(self.digest("mã", nonce)).decode().translate(SPELLED)
        return "-".join(spelled[at : at + 4] for at in range(0, CODE_LENGTH, 4))

    def sender(self, address: str) -> str:
        return self.digest("nơi gửi", str(int(self.clock()) // DAY), address).hex()[:32]


def hashed(code: str) -> str:
    return hashlib.sha256(code.upper().translate(READ).encode()).hexdigest()
