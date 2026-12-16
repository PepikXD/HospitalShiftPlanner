"""Automated unittest suite for SchedulerEngine controls, logging, and DoctorProfileStore."""

import multiprocessing
import os
import sys
import tempfile
import time
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from models.doctor import (
    Doctor,
    SHIFT_DAY,
    SHIFT_NIGHT,
    STATE_AVAILABLE,
    STATE_PREFERRED,
    STATE_UNAVAILABLE,
)
from models.hospital_config import HospitalConfig, MODE_LIMIT, MODE_TIMEOUT, MODE_UNLIMITED
from solver.scheduler_engine import SchedulerEngine
from utils.activity_logger import ActivityLogger
from utils.config_loader import ConfigLoader
from utils.profile_store import DoctorProfileStore


class TestEngineControls(unittest.TestCase):
    """Tests engine lifecycle controls, crash log analysis, concurrency, and profile memory."""

    def setUp(self):
        """Set up temporary workspace and scenario paths."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.logs_dir = os.path.join(self.temp_dir.name, "logs")
        self.scenarios_dir = os.path.join(PROJECT_ROOT, "config", "scenarios")

    def tearDown(self):
        """Clean up temporary files."""
        self.temp_dir.cleanup()

    def _load_scenario(self, filename):
        """Load one preset scenario configuration."""
        return ConfigLoader.load_from_file(os.path.join(self.scenarios_dir, filename))

    def _is_pid_alive(self, pid):
        """Return True if an OS process with pid is currently alive."""
        if pid is None or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    def test_engine_starts_idle(self):
        """SchedulerEngine must start in IDLE state with zero results."""
        engine = SchedulerEngine(logs_dir=self.logs_dir)
        status = engine.get_status()
        self.assertEqual(status.state, "IDLE")
        self.assertEqual(status.found_count, 0)
        self.assertEqual(status.total_tasks, 0)
        self.assertEqual(engine.get_results(), [])

    def test_pause_and_resume(self):
        """Pausing must halt worker progress until resume() restores RUNNING."""
        config = self._load_scenario("o4v_ctyri_tydny.json")
        config.worker_count = 2
        config.search_mode = MODE_UNLIMITED

        engine = SchedulerEngine(logs_dir=self.logs_dir)
        try:
            engine.start(config)
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                status = engine.get_status()
                if status.state == "RUNNING" and status.explored_branches > 0:
                    break
                time.sleep(0.03)
            self.assertEqual(engine.get_status().state, "RUNNING")

            engine.pause()
            self.assertEqual(engine.get_status().state, "PAUSED")
            # Give workers a moment to observe resume_event.clear().
            time.sleep(0.25)
            snap_a = engine.get_status()
            time.sleep(0.35)
            snap_b = engine.get_status()
            self.assertEqual(snap_b.state, "PAUSED")
            self.assertEqual(snap_b.explored_branches, snap_a.explored_branches)
            self.assertEqual(snap_b.found_count, snap_a.found_count)

            engine.resume()
            self.assertEqual(engine.get_status().state, "RUNNING")
            progressed = False
            resume_deadline = time.monotonic() + 5.0
            while time.monotonic() < resume_deadline:
                now_status = engine.get_status()
                if now_status.explored_branches > snap_b.explored_branches or now_status.found_count > snap_b.found_count:
                    progressed = True
                    break
                time.sleep(0.05)
            self.assertTrue(progressed, "Výpočet se po resume() neobnovil.")
        finally:
            engine.shutdown_immediately()

    def test_restart_with_updated_config(self):
        """restart(new_config) must cancel the old run and complete using the new config."""
        long_config = self._load_scenario("o4v_ctyri_tydny.json")
        long_config.worker_count = 2
        long_config.search_mode = MODE_UNLIMITED

        short_config = self._load_scenario("vo1_jednoduchy.json")
        short_config.worker_count = 2
        short_config.search_mode = MODE_UNLIMITED

        engine = SchedulerEngine(logs_dir=self.logs_dir)
        try:
            engine.start(long_config)
            time.sleep(0.2)
            engine.restart(short_config)

            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                status = engine.get_status()
                if status.state == "FINISHED":
                    break
                time.sleep(0.03)

            final_status = engine.get_status()
            results = engine.get_results()
            self.assertEqual(final_status.state, "FINISHED")
            self.assertEqual(final_status.found_count, 4)
            self.assertEqual(len(results), 4)
            self.assertEqual(len(results[0].assignments), 2)
        finally:
            engine.shutdown_immediately()

    def test_mode_timeout(self):
        """MODE_TIMEOUT must stop execution near timeout_seconds and transition to TIMEOUT."""
        config = self._load_scenario("o4v_ctyri_tydny.json")
        config.worker_count = 2
        config.search_mode = MODE_TIMEOUT
        config.timeout_seconds = 1.0

        engine = SchedulerEngine(logs_dir=self.logs_dir)
        try:
            engine.start(config)
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                status = engine.get_status()
                if status.state in ("TIMEOUT", "FINISHED", "ERROR", "STOPPED"):
                    break
                time.sleep(0.05)

            final_status = engine.get_status()
            self.assertEqual(final_status.state, "TIMEOUT")
            self.assertGreaterEqual(final_status.elapsed_seconds, 0.7)
            self.assertLess(final_status.elapsed_seconds, 5.0)
            self.assertGreater(final_status.found_count, 0)
            self.assertGreater(len(engine.get_results()), 0)
        finally:
            engine.shutdown_immediately()

    def test_shutdown_immediately_leaves_zero_alive_workers(self):
        """shutdown_immediately() must terminate all spawned worker processes cleanly."""
        config = self._load_scenario("o4v_ctyri_tydny.json")
        config.worker_count = 4
        config.search_mode = MODE_UNLIMITED

        engine = SchedulerEngine(logs_dir=self.logs_dir)
        recorded_pids = []
        try:
            engine.start(config)
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                status = engine.get_status()
                pids = [w["pid"] for w in status.worker_statuses if w.get("pid", 0) > 0]
                if len(pids) == 4:
                    recorded_pids = pids
                    break
                time.sleep(0.03)

            self.assertEqual(len(recorded_pids), 4)
            log_path = engine.get_status().log_file_path

            engine.shutdown_immediately()
            self.assertEqual(engine.get_status().state, "STOPPED")

            time.sleep(0.1)
            alive_children = [
                p for p in engine.mp_ctx.active_children()
                if p.pid in recorded_pids and p.is_alive()
            ]
            self.assertEqual(alive_children, [])
            for pid in recorded_pids:
                self.assertFalse(
                    self._is_pid_alive(pid),
                    "Worker proces PID " + str(pid) + " zůstal živý po shutdown_immediately().",
                )

            analysis = ActivityLogger.analyze_log_file(log_path)
            self.assertTrue(analysis["run_aborted"])
        finally:
            engine.shutdown_immediately()

    def test_activity_logger_post_crash_interrupted_tasks(self):
        """ActivityLogger must detect unfinished tasks and tolerate a truncated JSON crash tail."""
        log_path = ActivityLogger.create_log_path(logs_dir=self.logs_dir, prefix="crash_sim")
        ActivityLogger.write_event(log_path, None, "RUN_STARTED", "engine", {"days_count": 7})
        ActivityLogger.write_event(log_path, None, "WORKER_STARTED", "worker-0", {"worker_id": 0})
        ActivityLogger.write_event(log_path, None, "TASK_CLAIMED", "worker-0", {"task_id": 0})
        ActivityLogger.write_event(log_path, None, "TASK_FINISHED", "worker-0", {"task_id": 0})
        ActivityLogger.write_event(log_path, None, "TASK_CLAIMED", "worker-0", {"task_id": 1})
        ActivityLogger.write_event(log_path, None, "TASK_CLAIMED", "worker-1", {"task_id": 2})

        # Simulate an abrupt OS power loss mid-write at the end of the JSONL file.
        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write('{"timestamp": "2026-12-15T12:00:00", "event_type": "SOLU')

        analysis = ActivityLogger.analyze_log_file(log_path)
        self.assertEqual(analysis["run_status"], "RUN_STARTED")
        self.assertEqual(analysis["interrupted_tasks"], [1, 2])
        self.assertEqual(analysis["malformed_lines"], 1)
        self.assertTrue(analysis["has_truncated_tail"])
        self.assertTrue(analysis["is_crash_suspected"])

    def test_two_concurrent_engines_without_log_collision(self):
        """Two SchedulerEngine instances running simultaneously must use distinct logs and results."""
        config_a = self._load_scenario("vo1_jednoduchy.json")
        config_a.worker_count = 2

        config_b = self._load_scenario("vu3_chirurgie.json")
        config_b.worker_count = 2
        config_b.search_mode = MODE_LIMIT
        config_b.solution_limit = 5

        engine_a = SchedulerEngine(logs_dir=self.logs_dir)
        engine_b = SchedulerEngine(logs_dir=self.logs_dir)
        try:
            engine_a.start(config_a)
            engine_b.start(config_b)

            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                sa = engine_a.get_status()
                sb = engine_b.get_status()
                if sa.state == "FINISHED" and sb.state == "FINISHED":
                    break
                time.sleep(0.03)

            sa = engine_a.get_status()
            sb = engine_b.get_status()
            self.assertEqual(sa.state, "FINISHED")
            self.assertEqual(sb.state, "FINISHED")
            self.assertNotEqual(sa.log_file_path, sb.log_file_path)
            self.assertEqual(sa.found_count, 4)
            self.assertEqual(sb.found_count, 5)
            self.assertEqual(len(engine_a.get_results()), 4)
            self.assertEqual(len(engine_b.get_results()), 5)

            analysis_a = ActivityLogger.analyze_log_file(sa.log_file_path)
            analysis_b = ActivityLogger.analyze_log_file(sb.log_file_path)
            self.assertEqual(analysis_a["malformed_lines"], 0)
            self.assertEqual(analysis_b["malformed_lines"], 0)
            self.assertEqual(analysis_a["interrupted_tasks"], [])
            self.assertEqual(analysis_b["interrupted_tasks"], [])
            self.assertEqual(analysis_a["run_status"], "RUN_FINISHED")
            self.assertEqual(analysis_b["run_status"], "RUN_FINISHED")
        finally:
            engine_a.shutdown_immediately()
            engine_b.shutdown_immediately()

    def test_doctor_profile_store_save_and_reload_across_periods(self):
        """DoctorProfileStore must save weekly patterns and align them when preloading new periods."""
        store_path = os.path.join(self.temp_dir.name, "doctor_profiles.json")
        store = DoctorProfileStore(file_path=store_path)

        cyril = Doctor(
            name="Cyril",
            qualifications=["chirurgie", "intenzivní medicína"],
            min_shifts_total=2,
            max_shifts_total=6,
            min_shifts_per_week=1,
            max_shifts_per_week=3,
            min_day_shifts_per_week=0,
            min_night_shifts_per_week=1,
            max_consecutive_days=4,
            max_consecutive_nights=2,
        )
        cyril.ensure_days(7)
        # Monday (0) and Tuesday (1) unavailable on DAY; Friday (4) prefers NIGHT.
        cyril.set_slot_state(0, SHIFT_DAY, STATE_UNAVAILABLE)
        cyril.set_slot_state(1, SHIFT_DAY, STATE_UNAVAILABLE)
        cyril.set_slot_state(4, SHIFT_NIGHT, STATE_PREFERRED)

        store.save_doctor_profile(cyril, start_weekday=0)
        self.assertEqual(store.list_saved_doctor_names(), ["Cyril"])

        # Reload for a 14-day period starting on Wednesday (start_weekday=2).
        reloaded = store.load_doctor_for_period("Cyril", days_count=14, start_weekday=2)
        self.assertIsNotNone(reloaded)
        self.assertEqual(len(reloaded.schedule_grid), 14)
        self.assertEqual(reloaded.qualifications, ["chirurgie", "intenzivní medicína"])
        self.assertEqual(reloaded.min_shifts_total, 2)
        self.assertEqual(reloaded.max_consecutive_nights, 2)

        # Day 2 (Wed+2=Fri), Day 5 (Wed+5=Mon), Day 6 (Wed+6=Tue), Day 9 (Fri next week).
        self.assertEqual(reloaded.get_slot_state(2, SHIFT_NIGHT), STATE_PREFERRED)
        self.assertEqual(reloaded.get_slot_state(9, SHIFT_NIGHT), STATE_PREFERRED)
        self.assertEqual(reloaded.get_slot_state(5, SHIFT_DAY), STATE_UNAVAILABLE)
        self.assertEqual(reloaded.get_slot_state(6, SHIFT_DAY), STATE_UNAVAILABLE)
        self.assertEqual(reloaded.get_slot_state(0, SHIFT_DAY), STATE_AVAILABLE)

        # Test apply_remembered_profiles onto a new HospitalConfig with remembered + unknown doctor.
        new_config = HospitalConfig(
            days_count=14,
            start_weekday=2,
            doctors=[Doctor("Cyril"), Doctor("Nový")],
        )
        applied_count = store.apply_remembered_profiles(new_config)
        self.assertEqual(applied_count, 1)
        self.assertEqual(new_config.get_doctor_by_name("Cyril").get_slot_state(5, SHIFT_DAY), STATE_UNAVAILABLE)
        self.assertEqual(new_config.get_doctor_by_name("Cyril").min_night_shifts_per_week, 1)
        self.assertEqual(new_config.get_doctor_by_name("Nový").get_slot_state(5, SHIFT_DAY), STATE_AVAILABLE)

        self.assertTrue(store.delete_doctor_profile("Cyril"))
        self.assertEqual(store.list_saved_doctor_names(), [])


if __name__ == "__main__":
    unittest.main()
