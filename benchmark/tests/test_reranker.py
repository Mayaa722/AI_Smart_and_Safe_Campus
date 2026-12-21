"""Exercise device selection without downloading model weights or contacting a provider."""
import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from smartcampus.index import Reranker


@pytest.fixture
def setup_models(monkeypatch):
    cuda = Mock(return_value=True)
    torch = SimpleNamespace(cuda=SimpleNamespace(is_available=cuda), float16="fp16")
    gpu, cpu = Mock(), Mock()
    cpu.float.return_value = cpu
    cpu.predict.return_value = np.arange(30, dtype=np.float32)
    gpu.predict.return_value = np.arange(30, dtype=np.float16)

    def build(name, device, **kwargs):
        assert name == "test"
        if device == "cuda":
            assert kwargs == {"model_kwargs": {"dtype": "fp16"}}
            return gpu
        assert device == "cpu"
        return cpu

    factory = Mock(side_effect=build)
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(CrossEncoder=factory))
    return Reranker("test"), cuda, factory, gpu, cpu


PAIRS = [("question", str(i)) for i in range(30)]


@pytest.mark.parametrize("available", [True, False])
def test_scores_every_candidate_in_batches_of_eight(setup_models, available):
    model, cuda, factory, gpu, cpu = setup_models
    cuda.return_value = available
    for _ in range(2):
        np.testing.assert_array_equal(model.predict(PAIRS), np.arange(30))
    assert model.device == ("cuda" if available else "cpu")
    assert factory.call_count == 1
    (gpu if available else cpu).predict.assert_called_with(PAIRS, batch_size=8)
    (cpu if available else gpu).predict.assert_not_called()
    if not available:
        cpu.float.assert_called_once()


@pytest.mark.parametrize("failure", ["probe", "init", "oom", "nan", "partial"])
def test_full_retry_sticks_to_cpu(setup_models, failure, caplog):
    model, cuda, factory, gpu, cpu = setup_models
    if failure == "probe":
        cuda.side_effect = RuntimeError("private details")
    elif failure == "init":
        factory.side_effect = [RuntimeError("private details"), cpu]
    elif failure == "oom":
        gpu.predict.side_effect = RuntimeError("private details")
    elif failure == "nan":
        gpu.predict.return_value = [float("nan")] * 30
    else:
        gpu.predict.return_value = [0.3] * 8
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            np.testing.assert_array_equal(model.predict(PAIRS), np.arange(30))
    assert model.device == "cpu" and cuda.call_count == 1
    assert cpu.predict.call_count == 2 and gpu.predict.call_count <= 1
    cpu.predict.assert_called_with(PAIRS, batch_size=8)
    assert "CPU FP32" in caplog.text and "private details" not in caplog.text


def test_cpu_failure_never_silently_skips_reranking(setup_models):
    model, cuda, _, _, cpu = setup_models
    cuda.return_value = False
    cpu.predict.return_value = [float("inf")] * 30
    with pytest.raises(ValueError, match="Invalid reranker scores"):
        model.predict(PAIRS)
