"""Tests for pipeline checkpointing."""

import json

import pytest

from agent_tool_hub.checkpoint import PipelineCheckpoint


@pytest.fixture
def cache_dir(tmp_path):
    """Provide a temporary cache directory."""
    return tmp_path / ".cache"


@pytest.fixture
def checkpoint(cache_dir):
    """Provide a PipelineCheckpoint with 1-hour TTL."""
    return PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=1)


def test_save_and_load(checkpoint):
    checkpoint.save(phase="01_search_repos", data=[{"full_name": "owner/repo"}])
    loaded = checkpoint.load(phase="01_search_repos")
    assert loaded == [{"full_name": "owner/repo"}]


def test_is_fresh_returns_false_when_no_cache(checkpoint):
    assert checkpoint.is_fresh(phase="01_search_repos") is False


def test_is_fresh_returns_true_after_save(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    assert checkpoint.is_fresh(phase="01_search_repos") is True


def test_is_fresh_returns_false_when_expired(cache_dir):
    checkpoint = PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=0)
    checkpoint.save(phase="01_search_repos", data=["test"])
    # TTL of 0 hours means immediately expired
    assert checkpoint.is_fresh(phase="01_search_repos") is False


def test_clear_removes_all_cached_data(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    checkpoint.save(phase="02_awesome_repos", data=["test2"])
    checkpoint.clear()
    assert checkpoint.is_fresh(phase="01_search_repos") is False
    assert checkpoint.is_fresh(phase="02_awesome_repos") is False


def test_save_creates_cache_directory(cache_dir):
    checkpoint = PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=1)
    assert not cache_dir.exists()
    checkpoint.save(phase="01_search_repos", data=["test"])
    assert cache_dir.exists()


def test_metadata_tracks_timestamps(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    metadata_path = checkpoint._cache_dir / "metadata.json"
    assert metadata_path.exists()
    metadata = json.loads(metadata_path.read_text())
    assert "01_search_repos" in metadata
    assert "timestamp" in metadata["01_search_repos"]


def test_save_uses_atomic_write(checkpoint, cache_dir):
    """Verify save writes via tmp file (no .tmp left behind)."""
    checkpoint.save(phase="test_phase", data=["hello"])
    # The .tmp file should not exist after a successful save
    tmp_path = cache_dir / "test_phase.json.tmp"
    assert not tmp_path.exists()
    # But the .json file should exist and be valid
    phase_path = cache_dir / "test_phase.json"
    assert phase_path.exists()
    loaded = json.loads(phase_path.read_text())
    assert loaded == ["hello"]


def test_cleanup_stale_tmp_files(checkpoint, cache_dir):
    """Verify stale .tmp files are removed on cleanup."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    stale_tmp = cache_dir / "partial.json.tmp"
    stale_tmp.write_text('{"incomplete": true}')
    assert stale_tmp.exists()

    checkpoint.cleanup_stale_tmp_files()
    assert not stale_tmp.exists()


def test_load_partial_returns_empty_dict_when_no_data(checkpoint):
    result = checkpoint.load_partial(phase="02a_readmes")
    assert result == {}


def test_save_partial_and_load_partial(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"owner/repo1": "readme1"})
    loaded = checkpoint.load_partial(phase="02a_readmes")
    assert loaded == {"owner/repo1": "readme1"}


def test_save_partial_accumulates(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"owner/repo1": "readme1"})
    checkpoint.save_partial(
        phase="02a_readmes",
        partial_data={"owner/repo1": "readme1", "owner/repo2": "readme2"},
    )
    loaded = checkpoint.load_partial(phase="02a_readmes")
    assert loaded == {"owner/repo1": "readme1", "owner/repo2": "readme2"}


def test_partial_checkpoint_is_not_fresh(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"key": "value"})
    assert checkpoint.is_fresh(phase="02a_readmes") is False


def test_complete_save_after_partial_is_fresh(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"key": "value"})
    checkpoint.save(phase="02a_readmes", data=["final result"])
    assert checkpoint.is_fresh(phase="02a_readmes") is True
    assert checkpoint.load(phase="02a_readmes") == ["final result"]
