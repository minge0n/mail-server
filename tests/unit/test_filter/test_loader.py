"""Unit tests for filter_service.loader — custom filter plugin loader."""

from __future__ import annotations

import pytest

from filter_service.loader import _conforms_to_protocol

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FullyConformant:
    """Object that satisfies the SpamFilter protocol."""

    name = "test-filter"
    weight = 1.0

    async def initialize(self) -> None:
        pass

    async def evaluate(self, message: object, context: object) -> object:
        pass

    async def shutdown(self) -> None:
        pass


class _MissingName:
    weight = 1.0

    async def initialize(self) -> None:
        pass

    async def evaluate(self, message: object, context: object) -> object:
        pass

    async def shutdown(self) -> None:
        pass


class _MissingWeight:
    name = "test"

    async def initialize(self) -> None:
        pass

    async def evaluate(self, message: object, context: object) -> object:
        pass

    async def shutdown(self) -> None:
        pass


class _MissingEvaluate:
    name = "test"
    weight = 1.0

    async def initialize(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


class _MissingInitialize:
    name = "test"
    weight = 1.0

    async def evaluate(self, message: object, context: object) -> object:
        pass

    async def shutdown(self) -> None:
        pass


class _MissingShutdown:
    name = "test"
    weight = 1.0

    async def initialize(self) -> None:
        pass

    async def evaluate(self, message: object, context: object) -> object:
        pass


class _EvaluateNotCallable:
    name = "test"
    weight = 1.0
    evaluate = "not a function"

    async def initialize(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass


# ===========================================================================
# _conforms_to_protocol()
# ===========================================================================


class TestConformsToProtocol:
    @pytest.mark.unit
    def test_fully_conformant(self) -> None:
        assert _conforms_to_protocol(_FullyConformant()) is True

    @pytest.mark.unit
    def test_missing_name(self) -> None:
        assert _conforms_to_protocol(_MissingName()) is False

    @pytest.mark.unit
    def test_missing_weight(self) -> None:
        assert _conforms_to_protocol(_MissingWeight()) is False

    @pytest.mark.unit
    def test_missing_evaluate(self) -> None:
        assert _conforms_to_protocol(_MissingEvaluate()) is False

    @pytest.mark.unit
    def test_missing_initialize(self) -> None:
        assert _conforms_to_protocol(_MissingInitialize()) is False

    @pytest.mark.unit
    def test_missing_shutdown(self) -> None:
        assert _conforms_to_protocol(_MissingShutdown()) is False

    @pytest.mark.unit
    def test_evaluate_not_callable(self) -> None:
        assert _conforms_to_protocol(_EvaluateNotCallable()) is False

    @pytest.mark.unit
    def test_plain_object(self) -> None:
        assert _conforms_to_protocol(object()) is False

    @pytest.mark.unit
    def test_dict_does_not_conform(self) -> None:
        assert _conforms_to_protocol({"name": "x", "weight": 1.0}) is False
