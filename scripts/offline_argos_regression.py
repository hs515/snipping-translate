"""Regression checks for strict-offline Argos translation helpers.

Run:
    python scripts/offline_argos_regression.py
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from snipping_translate.core.translation_service import (
    _RuleBasedSentencizer,
    _block_network_access,
    TranslationService,
)


class _DummyPackageTranslation:
    def __init__(self):
        self.pkg = object()
        self.sentencizer = object()


class _DummyCachedTranslation:
    def __init__(self, underlying):
        self.underlying = underlying


def _test_wrapper_override() -> None:
    service = TranslationService("argos", strict_offline=True)
    leaf = _DummyPackageTranslation()
    wrapped = _DummyCachedTranslation(leaf)

    service._force_offline_rule_based_sentencizer(wrapped)

    assert isinstance(leaf.sentencizer, _RuleBasedSentencizer), (
        "Expected underlying PackageTranslation sentencizer to be overridden"
    )


def _test_thread_network_block() -> None:
    with _block_network_access():
        try:
            socket.create_connection(("example.com", 443), timeout=0.1)
        except RuntimeError:
            return

    raise AssertionError("Expected runtime network call to be blocked in strict offline context")


def main() -> None:
    _test_wrapper_override()
    _test_thread_network_block()
    print("PASS: strict-offline Argos regression checks")


if __name__ == "__main__":
    main()
