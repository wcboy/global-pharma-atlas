#!/usr/bin/env python3
"""
Unit tests for IEVBP optimization implementations (S-001 to S-004).

Tests cover:
- S-001: Deterministic hash-based midcheck sampling
- S-002: MilestoneIndex constants in criteria_sync.py
- S-003: ProSpecCircuitBreaker escalation integration
- S-004: General coverage for new methods

Run with: python -m pytest tests/test_ievbp_optimizations.py -v
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

# Add project paths
BOT100_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(BOT100_ROOT / "src"))
sys.path.insert(0, str(BOT100_ROOT / ".agents" / "skills" / "prospec" / "experts" / "IEVBP" / "scripts"))


# =============================================================================
# Test Fixtures
# =============================================================================

@dataclass
class MockBatchResult:
    """Mock BatchResult for testing."""
    batch_id: int
    provinces_processed: list
    successful: list
    failed: list
    needs_manual_review: list
    extraction_coverage: dict


@pytest.fixture
def sample_batch_result():
    """Create a sample batch result for testing."""
    return MockBatchResult(
        batch_id=1,
        provinces_processed=["北京", "天津", "河北"],
        successful=["北京", "天津"],
        failed=["河北"],
        needs_manual_review=[],
        extraction_coverage={"北京": 0.9, "天津": 0.85, "河北": 0.3},
    )


@pytest.fixture
def healthy_batch_result():
    """Create a healthy batch result (no failures, high coverage)."""
    return MockBatchResult(
        batch_id=1,
        provinces_processed=["北京", "天津", "河北"],
        successful=["北京", "天津", "河北"],
        failed=[],
        needs_manual_review=[],
        extraction_coverage={"北京": 0.95, "天津": 0.92, "河北": 0.88},
    )


# =============================================================================
# S-001: Deterministic Hash-based Midcheck Sampling Tests
# =============================================================================

class TestDeterministicMidcheckSampling:
    """Tests for S-001: Deterministic hash-based midcheck sampling."""

    def test_midcheck_triggered_on_failure(self, sample_batch_result):
        """Midcheck should always trigger when there are failures."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Should trigger because sample_batch_result has failures
        result = orchestrator.should_trigger_midcheck(sample_batch_result)
        assert result is True

    def test_midcheck_triggered_on_low_coverage(self, healthy_batch_result):
        """Midcheck should trigger when coverage is below threshold."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Modify to have low coverage
        healthy_batch_result.extraction_coverage = {"北京": 0.5, "天津": 0.6, "河北": 0.7}

        result = orchestrator.should_trigger_midcheck(healthy_batch_result)
        assert result is True

    def test_deterministic_sampling_is_reproducible(self, healthy_batch_result):
        """Same batch_id should always produce same sampling decision."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Run multiple times - should get same result
        results = [
            orchestrator.should_trigger_midcheck(healthy_batch_result, deterministic=True)
            for _ in range(10)
        ]

        # All results should be identical
        assert len(set(results)) == 1

    def test_deterministic_vs_random_difference(self, healthy_batch_result):
        """Deterministic mode should differ from random mode in behavior."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Get deterministic result
        det_result = orchestrator.should_trigger_midcheck(healthy_batch_result, deterministic=True)

        # With random mode, running multiple times might give different results
        # (though not guaranteed due to randomness)
        [
            orchestrator.should_trigger_midcheck(healthy_batch_result, deterministic=False)
            for _ in range(20)
        ]

        # Deterministic should always be the same
        assert det_result == orchestrator.should_trigger_midcheck(healthy_batch_result, deterministic=True)

        # Random results might vary (but not guaranteed)
        # This test mainly verifies both modes work without error

    def test_different_batch_ids_different_sampling(self):
        """Different batch IDs should have independent sampling decisions."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        results = []
        for batch_id in range(1, 7):
            batch = MockBatchResult(
                batch_id=batch_id,
                provinces_processed=["A"],
                successful=["A"],
                failed=[],
                needs_manual_review=[],
                extraction_coverage={"A": 0.95},
            )
            results.append(orchestrator.should_trigger_midcheck(batch, deterministic=True))

        # Results should be consistent per batch_id
        for batch_id in range(1, 7):
            batch = MockBatchResult(
                batch_id=batch_id,
                provinces_processed=["A"],
                successful=["A"],
                failed=[],
                needs_manual_review=[],
                extraction_coverage={"A": 0.95},
            )
            assert orchestrator.should_trigger_midcheck(batch, deterministic=True) == results[batch_id - 1]

    def test_trigger_midcheck_with_deterministic_param(self, sample_batch_result):
        """trigger_midcheck should support deterministic parameter."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        result = orchestrator.trigger_midcheck(sample_batch_result, deterministic=True)

        assert result["triggered"] is True
        assert result["batch_id"] == 1


# =============================================================================
# S-002: MilestoneIndex Constants Tests
# =============================================================================

class TestMilestoneIndexConstants:
    """Tests for S-002: MilestoneIndex constants in criteria_sync.py."""

    def test_milestone_index_started_always_m1(self):
        """Started milestone should always be M1."""
        from criteria_sync import MilestoneIndex

        for num_deliverables in [0, 1, 3, 5, 10]:
            idx = MilestoneIndex(num_deliverables)
            assert idx.started == 1

    def test_milestone_index_complete_position(self):
        """Complete milestone should be at the correct position."""
        from criteria_sync import MilestoneIndex

        test_cases = [
            (0, 2),   # 0 deliverables: M1=started, M2=complete
            (1, 3),   # 1 deliverable: M1=started, M2=deliverable, M3=complete
            (3, 5),   # 3 deliverables: M1=started, M2-M4=deliverables, M5=complete
            (5, 7),   # 5 deliverables: M1=started, M2-M6=deliverables, M7=complete
        ]

        for num_deliverables, expected_complete in test_cases:
            idx = MilestoneIndex(num_deliverables)
            assert idx.complete == expected_complete, \
                f"Failed for {num_deliverables} deliverables: expected M{expected_complete}, got M{idx.complete}"

    def test_milestone_index_deliverables_list(self):
        """Deliverables should have correct milestone indices."""
        from criteria_sync import MilestoneIndex

        idx = MilestoneIndex(num_deliverables=3)

        assert idx.deliverables == [2, 3, 4]

    def test_milestone_index_deliverable_position(self):
        """Individual deliverable positions should be correct."""
        from criteria_sync import MilestoneIndex

        idx = MilestoneIndex(num_deliverables=5)

        assert idx.deliverable_index(0) == 2
        assert idx.deliverable_index(1) == 3
        assert idx.deliverable_index(4) == 6

    def test_convenience_functions(self):
        """Convenience functions should work correctly."""
        from criteria_sync import get_complete_milestone, get_started_milestone

        assert get_started_milestone() == 1
        assert get_complete_milestone(3) == 5
        assert get_complete_milestone(0) == 2

    def test_offset_constants(self):
        """Offset constants should be defined correctly."""
        from criteria_sync import MilestoneIndex

        assert MilestoneIndex.OFFSET_STARTED == 1
        assert MilestoneIndex.OFFSET_DELIVERABLE == 2


# =============================================================================
# S-003: ProSpecCircuitBreaker Escalation Tests
# =============================================================================

class TestProSpecCircuitBreakerEscalation:
    """Tests for S-003: Real escalation integration."""

    @pytest.fixture
    def temp_project_dir(self, tmp_path):
        """Create a temporary project directory for testing."""
        # Create minimal structure
        expert_dir = tmp_path / ".agents" / "skills" / "prospec" / "experts" / "IEVBP"
        expert_dir.mkdir(parents=True)

        # Create minimal pipeline.json
        pipeline = {
            "version": "4.1",
            "stages": [
                {"id": "S1_SCRAPING", "max_retries": 3},
                {"id": "S3_LLM_EXTRACTION", "max_retries": 3},
            ]
        }
        (expert_dir / "pipeline.json").write_text(json.dumps(pipeline))

        # Create src directory with connectors stub
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "__init__.py").write_text("")
        (src_dir / "connectors.py").write_text("""
class OmniNotifier:
    def escalate(self, message, severity="critical"):
        return {"telegram": True, "feishu": True}
""")

        return tmp_path

    def test_circuit_breaker_initialization(self, temp_project_dir):
        """Circuit breaker should initialize correctly."""
        from bot100.harness.resilience.prospec_circuit_breaker import ProSpecCircuitBreaker

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        assert "S1_SCRAPING" in breaker.stage_states
        assert "S3_LLM_EXTRACTION" in breaker.stage_states

    def test_can_proceed_when_healthy(self, temp_project_dir):
        """Can proceed should return True when stage is healthy."""
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
        )

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        assert breaker.can_proceed("S1_SCRAPING") is True

    def test_record_failure_transitions_state(self, temp_project_dir):
        """Recording failure should transition state correctly."""
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        # Record failure (stage has max_retries=3)
        state = breaker.record_failure("S1_SCRAPING", reason="Test failure")
        assert state == ProSpecCircuitState.DEGRADED

        # Record more failures until blocked
        breaker.record_failure("S1_SCRAPING", reason="Test failure 2")
        breaker.record_failure("S1_SCRAPING", reason="Test failure 3")

        state = breaker.get_stage_state("S1_SCRAPING")
        assert state.state == ProSpecCircuitState.BLOCKED
        assert breaker.can_proceed("S1_SCRAPING") is False

    def test_record_success_resets_state(self, temp_project_dir):
        """Recording success should reset state to healthy."""
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        # Record a failure first
        breaker.record_failure("S1_SCRAPING", reason="Test")

        # Then record success
        breaker.record_success("S1_SCRAPING")

        state = breaker.get_stage_state("S1_SCRAPING")
        assert state.state == ProSpecCircuitState.HEALTHY
        assert state.retry_count == 0

    def test_force_block(self, temp_project_dir):
        """Force block should immediately block a stage."""
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        breaker.force_block("S1_SCRAPING", reason="E5 CRITICAL finding")

        state = breaker.get_stage_state("S1_SCRAPING")
        assert state.state == ProSpecCircuitState.BLOCKED
        assert breaker.can_proceed("S1_SCRAPING") is False

    def test_reset_blocked_stage(self, temp_project_dir):
        """Reset should unblock a blocked stage."""
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        # Block the stage
        breaker.force_block("S1_SCRAPING", reason="Test")

        # Reset it
        breaker.reset("S1_SCRAPING")

        state = breaker.get_stage_state("S1_SCRAPING")
        assert state.state == ProSpecCircuitState.HEALTHY

    def test_event_logging(self, temp_project_dir):
        """Events should be logged correctly."""
        from bot100.harness.resilience.prospec_circuit_breaker import ProSpecCircuitBreaker

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        # Generate some events
        breaker.record_failure("S1_SCRAPING", reason="Test failure")
        breaker.record_success("S3_LLM_EXTRACTION")

        # Check event log
        assert len(breaker.event_log) == 2
        assert breaker.event_log[0].event_type == "failure"
        assert breaker.event_log[1].event_type == "success"

    def test_status_report_generation(self, temp_project_dir):
        """Status report should be generated correctly."""
        from bot100.harness.resilience.prospec_circuit_breaker import ProSpecCircuitBreaker

        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(temp_project_dir),
        )

        report = breaker.generate_status_report()

        assert "ProSpec Circuit Breaker Status" in report
        assert "IEVBP" in report
        assert "S1_SCRAPING" in report


# =============================================================================
# S-004: Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for all optimizations together."""

    def test_full_batch_execution_flow(self, sample_batch_result):
        """Test complete batch execution with midcheck."""
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Mock execute function
        def mock_execute(batch_id, **kwargs):
            return sample_batch_result

        # Execute with midcheck
        batch_result, midcheck_result = orchestrator.execute_batch_with_midcheck(
            batch_id=1,
            execute_fn=mock_execute,
            deterministic=True,
        )

        assert batch_result.batch_id == 1
        assert midcheck_result["triggered"] is True

    def test_criteria_sync_with_milestone_constants(self, tmp_path):
        """Test criteria sync using milestone constants."""
        from criteria_sync import CriteriaSynchronizer

        # Create test structure
        expert_dir = tmp_path / ".agents" / "skills" / "prospec" / "experts" / "IEVBP"
        expert_dir.mkdir(parents=True)

        pipeline = {
            "version": "4.1",
            "stages": [
                {
                    "id": "S1_SCRAPING",
                    "name": "Scraping",
                    "deliverables": [
                        {"file": "test.json", "description": "Test file"}
                    ]
                }
            ]
        }
        (expert_dir / "pipeline.json").write_text(json.dumps(pipeline))

        criteria = {"version": "4.1", "stages": {}}
        (expert_dir / "criteria.json").write_text(json.dumps(criteria))

        # Test synchronizer
        syncer = CriteriaSynchronizer(
            expert_id="IEVBP",
            project_dir=str(tmp_path)
        )

        # Load data first (required before generate)
        syncer.load_all()

        # Generate specter criteria
        content = syncer.generate_specter_criteria()

        # Verify milestone numbering
        assert "S1_SCRAPING-M1" in content  # Started
        assert "S1_SCRAPING-M2" in content  # Deliverable
        assert "S1_SCRAPING-M3" in content  # Complete


# =============================================================================
# Bug Fix Tests (BUG-001 to BUG-004)
# =============================================================================

class TestBugFixes:
    """Tests for bug fixes identified in deep code review."""

    def test_bug001_harness_list_format(self, tmp_path):
        """
        BUG-001: harness.json should support both list and dict formats.

        ProSpec standard uses list format: [{"id": "S1", "status": "pending"}]
        CircuitBreaker should handle both.
        """
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
        )

        # Create minimal structure
        expert_dir = tmp_path / ".agents" / "skills" / "prospec" / "experts" / "IEVBP"
        expert_dir.mkdir(parents=True)

        pipeline = {
            "version": "4.1",
            "stages": [
                {"id": "S1_SCRAPING", "max_retries": 3},
                {"id": "S3_LLM_EXTRACTION", "max_retries": 3},
            ]
        }
        (expert_dir / "pipeline.json").write_text(json.dumps(pipeline))

        # Create harness.json in LIST format (ProSpec standard)
        harness_list = {
            "stages": [
                {"id": "S1_SCRAPING", "status": "pending", "retry_count": 0},
                {"id": "S3_LLM_EXTRACTION", "status": "in_progress", "retry_count": 1},
            ]
        }
        harness_path = tmp_path / "harness.json"
        harness_path.write_text(json.dumps(harness_list))

        # Initialize circuit breaker - should NOT raise AttributeError
        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(tmp_path),
            harness_path=str(harness_path),
        )

        # Verify states loaded correctly
        assert "S1_SCRAPING" in breaker.stage_states
        assert "S3_LLM_EXTRACTION" in breaker.stage_states

        # S3 should be HEALTHY (in_progress maps to HEALTHY)
        s3_state = breaker.get_stage_state("S3_LLM_EXTRACTION")
        assert s3_state.retry_count == 1

    def test_bug001_harness_dict_format(self, tmp_path):
        """
        BUG-001: harness.json dict format should also work.

        CircuitBreaker's own output uses dict format.
        """
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        # Create minimal structure
        expert_dir = tmp_path / ".agents" / "skills" / "prospec" / "experts" / "IEVBP"
        expert_dir.mkdir(parents=True)

        pipeline = {
            "version": "4.1",
            "stages": [
                {"id": "S1_SCRAPING", "max_retries": 3},
            ]
        }
        (expert_dir / "pipeline.json").write_text(json.dumps(pipeline))

        # Create harness.json in DICT format (CircuitBreaker output)
        harness_dict = {
            "stages": {
                "S1_SCRAPING": {"status": "degraded", "retry_count": 2},
            }
        }
        harness_path = tmp_path / "harness.json"
        harness_path.write_text(json.dumps(harness_dict))

        # Initialize circuit breaker
        breaker = ProSpecCircuitBreaker(
            expert_id="IEVBP",
            project_dir=str(tmp_path),
            harness_path=str(harness_path),
        )

        # Verify state loaded
        s1_state = breaker.get_stage_state("S1_SCRAPING")
        assert s1_state.retry_count == 2
        assert s1_state.state == ProSpecCircuitState.DEGRADED

    def test_bug002_stable_hash(self, tmp_path):
        """
        BUG-002: CriteriaSynchronizer should use stable SHA256 hash.

        Python's hash() is randomized across sessions. SHA256 is deterministic.
        """
        from criteria_sync import CriteriaSynchronizer

        syncer = CriteriaSynchronizer(expert_id="IEVBP", project_dir=str(tmp_path))

        # Same content should always produce same hash
        content = "test content for hashing"
        hash1 = syncer._compute_stable_hash(content)
        hash2 = syncer._compute_stable_hash(content)

        assert hash1 == hash2
        assert len(hash1) == 64  # SHA256 produces 64 hex chars

        # Different content should produce different hash
        different_hash = syncer._compute_stable_hash("different content")
        assert hash1 != different_hash

    def test_bug003_status_mapping(self, tmp_path):
        """
        BUG-003: ProSpec status values should map to CircuitState correctly.

        Standard ProSpec values: pending, in_progress, review, done, failed
        CircuitState values: healthy, degraded, blocked_needs_human, recovering
        """
        from bot100.harness.resilience.prospec_circuit_breaker import (
            ProSpecCircuitBreaker,
            ProSpecCircuitState,
        )

        # Create minimal structure
        expert_dir = tmp_path / ".agents" / "skills" / "prospec" / "experts" / "IEVBP"
        expert_dir.mkdir(parents=True)

        pipeline = {
            "version": "4.1",
            "stages": [{"id": "S1", "max_retries": 3}],
        }
        (expert_dir / "pipeline.json").write_text(json.dumps(pipeline))

        # Test each status mapping
        test_cases = [
            ("pending", ProSpecCircuitState.HEALTHY),
            ("in_progress", ProSpecCircuitState.HEALTHY),
            ("review", ProSpecCircuitState.DEGRADED),
            ("done", ProSpecCircuitState.HEALTHY),
            ("completed", ProSpecCircuitState.HEALTHY),
            ("failed", ProSpecCircuitState.DEGRADED),
            ("blocked_needs_human", ProSpecCircuitState.BLOCKED),
            ("healthy", ProSpecCircuitState.HEALTHY),
            ("degraded", ProSpecCircuitState.DEGRADED),
        ]

        for status, expected_state in test_cases:
            harness = {"stages": [{"id": "S1", "status": status}]}
            harness_path = tmp_path / "harness.json"
            harness_path.write_text(json.dumps(harness))

            breaker = ProSpecCircuitBreaker(
                expert_id="IEVBP",
                project_dir=str(tmp_path),
                harness_path=str(harness_path),
            )

            actual_state = breaker.get_stage_state("S1").state
            assert actual_state == expected_state, \
                f"Status '{status}' should map to {expected_state}, got {actual_state}"

    def test_bug004_deterministic_param_consistency(self, sample_batch_result):
        """
        BUG-004: trigger_midcheck should pass deterministic param to _get_midcheck_trigger_reason.

        This ensures consistent behavior between should_trigger_midcheck and trigger_reason.
        """
        from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator

        orchestrator = E2BatchOrchestrator(bot_root=str(BOT100_ROOT))

        # Trigger with deterministic=True
        result_det = orchestrator.trigger_midcheck(sample_batch_result, deterministic=True)

        # Trigger with deterministic=False
        result_rand = orchestrator.trigger_midcheck(sample_batch_result, deterministic=False)

        # Both should have trigger_reason populated
        assert "trigger_reason" in result_det
        assert "trigger_reason" in result_rand

        # Deterministic result should mention "deterministic"
        assert "deterministic" in result_det["trigger_reason"] or "failed" in result_det["trigger_reason"]

        # Random result should mention "random"
        assert "random" in result_rand["trigger_reason"] or "failed" in result_rand["trigger_reason"]


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
