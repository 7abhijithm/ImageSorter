import pytest

from scan_device import adaptive_batches, select_device


class SimulatedOOM(Exception):
    pass


@pytest.mark.parametrize("preference,available,expected", [
    ("auto", False, "cpu"), ("auto", True, "cuda"),
    ("cpu", True, "cpu"), ("cuda", True, "cuda"),
])
def test_device_selection(preference, available, expected):
    assert select_device(preference, available) == expected


def test_unavailable_explicit_cuda():
    with pytest.raises(RuntimeError, match="CUDA is unavailable"):
        select_device("cuda", False)


def test_cuda_memory_retry_preserves_order_and_all_inputs():
    calls = []
    recovered = []

    def process(batch):
        calls.append(tuple(batch))
        if len(batch) > 2:
            raise SimulatedOOM
        return list(batch)

    batches = list(adaptive_batches(list(range(7)), 5, process, SimulatedOOM,
                                    lambda: recovered.append(True), cuda=True))
    assert [x for _, batch in batches for x in batch] == list(range(7))
    assert [end for end, _ in batches] == [2, 4, 6, 7]
    assert len(recovered) == 1
    assert calls[:2] == [(0, 1, 2, 3, 4), (0, 1)]


@pytest.mark.parametrize("cuda,size", [(False, 4), (True, 1)])
def test_unrecoverable_oom_propagates(cuda, size):
    def fail(_):
        raise SimulatedOOM

    with pytest.raises(SimulatedOOM):
        list(adaptive_batches([1, 2, 3, 4], size, fail, SimulatedOOM, lambda: None, cuda=cuda))


def test_other_errors_never_retried():
    def fail(_):
        raise ValueError("model failure")

    with pytest.raises(ValueError, match="model failure"):
        list(adaptive_batches([1, 2], 2, fail, SimulatedOOM, lambda: None, cuda=True))
