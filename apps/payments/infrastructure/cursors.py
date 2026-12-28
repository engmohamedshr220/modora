"""Signed cursor codecs for payment attempts and refunds."""

from modora.api.pagination import SignedCursorCodec


class PaymentAttemptCursors(SignedCursorCodec):
    def __init__(self):
        super().__init__(salt="modora.payment_attempts.cursor.v1")


class RefundCursors(SignedCursorCodec):
    def __init__(self):
        super().__init__(salt="modora.payment_refunds.cursor.v1")
