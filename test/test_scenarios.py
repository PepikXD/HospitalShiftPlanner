"""Automated unittest suite validating Moodle scheduling scenarios VO1 through R5X."""

import os
import sys
import tempfile
import time
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from models.doctor import SHIFT_DAY, SHIFT_NIGHT, STATE_PREFERRED, STATE_UNAVAILABLE
from models.hospital_config import HospitalConfig, MODE_LIMIT, MODE_UNLIMITED
from solver.rule_validator import RuleValidator
from solver.scheduler_engine import SchedulerEngine, solve_single_process
from utils.config_loader import ConfigLoader


class TestScenarios(unittest.TestCase):
    """Verifies solver accuracy, constraint enforcement, and performance on VO1-R5X."""

    def setUp(self):
        """Create an isolated temporary logs directory for each test."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.logs_dir = os.path.join(self.temp_dir.name, "logs")
        self.scenarios_dir = os.path.join(PROJECT_ROOT, "config", "scenarios")

    def tearDown(self):
        """Remove temporary test artifacts."""
        self.temp_dir.cleanup()

    def _load_scenario(self, filename):
        """Load one scenario JSON file from config/scenarios."""
        path = os.path.join(self.scenarios_dir, filename)
        return ConfigLoader.load_from_file(path)

    def _run_engine_until_done(self, config, timeout_seconds=20.0):
        """Run SchedulerEngine asynchronously and wait until it reaches a terminal state."""
        engine = SchedulerEngine(logs_dir=self.logs_dir)
        try:
            engine.start(config)
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                status = engine.get_status()
                if status.state in ("FINISHED", "TIMEOUT", "STOPPED", "ERROR"):
                    return (status, engine.get_results())
                time.sleep(0.02)
            self.fail("Výpočet neskončil v časovém limitu " + str(timeout_seconds) + " s.")
        finally:
            engine.shutdown_immediately()

    def _schedule_signature(self, result):
        """Convert a ScheduleResult into a hashable canonical tuple for duplicate checks."""
        days = []
        for entry in result.assignments:
            day_tuple = tuple(entry.get(SHIFT_DAY, []))
            night_tuple = tuple(entry.get(SHIFT_NIGHT, []))
            days.append((day_tuple, night_tuple))
        return tuple(days)

    def _assert_valid_schedule(self, config, result):
        """Independently verify every hospital rule and personal doctor constraint."""
        self.assertEqual(len(result.assignments), config.days_count)
        doctor_map = {}
        for doctor in config.doctors:
            doctor_map[doctor.name] = doctor

        total_counts = {}
        day_counts_week = {}
        night_counts_week = {}
        total_counts_week = {}
        worked_days_map = {}
        worked_nights_map = {}
        for doctor in config.doctors:
            total_counts[doctor.name] = 0
            worked_days_map[doctor.name] = []
            worked_nights_map[doctor.name] = []

        expected_pref_score = 0
        prev_night_set = set()

        for day_idx in range(config.days_count):
            entry = result.assignments[day_idx]
            day_docs = entry.get(SHIFT_DAY, [])
            night_docs = entry.get(SHIFT_NIGHT, [])

            req_day = config.get_required_doctors(day_idx, SHIFT_DAY)
            req_night = config.get_required_doctors(day_idx, SHIFT_NIGHT)
            self.assertEqual(len(day_docs), req_day, "Nesouhlasí počet denních lékařů v den " + str(day_idx))
            self.assertEqual(len(night_docs), req_night, "Nesouhlasí počet nočních lékařů v den " + str(day_idx))
            self.assertEqual(len(set(day_docs)), len(day_docs), "Duplicitní lékař na denní směně.")
            self.assertEqual(len(set(night_docs)), len(night_docs), "Duplicitní lékař na noční směně.")

            day_set = set(day_docs)
            night_set = set(night_docs)

            if config.max_one_shift_per_day:
                self.assertTrue(
                    day_set.isdisjoint(night_set),
                    "Lékař slouží denní i noční v jeden den: " + str(day_idx),
                )

            if config.forbid_day_after_night and day_idx > 0:
                self.assertTrue(
                    day_set.isdisjoint(prev_night_set),
                    "Lékař slouží denní po noční v den: " + str(day_idx),
                )

            weekday = config.get_weekday(day_idx)
            week_idx = day_idx // 7

            for shift_type, assigned_list in ((SHIFT_DAY, day_docs), (SHIFT_NIGHT, night_docs)):
                for name in assigned_list:
                    self.assertIn(name, doctor_map)
                    doc = doctor_map[name]
                    slot_state = doc.get_slot_state(day_idx, shift_type)
                    self.assertNotEqual(
                        slot_state,
                        STATE_UNAVAILABLE,
                        "Lékař {0} byl přiřazen na nedostupnou směnu den {1} ({2}).".format(
                            name, day_idx, shift_type
                        ),
                    )
                    if slot_state == STATE_PREFERRED:
                        expected_pref_score += 1

                    total_counts[name] += 1
                    total_counts_week[(name, week_idx)] = total_counts_week.get((name, week_idx), 0) + 1
                    if shift_type == SHIFT_DAY:
                        day_counts_week[(name, week_idx)] = day_counts_week.get((name, week_idx), 0) + 1
                    else:
                        night_counts_week[(name, week_idx)] = night_counts_week.get((name, week_idx), 0) + 1
                        worked_nights_map[name].append(day_idx)

                    if not worked_days_map[name] or worked_days_map[name][-1] != day_idx:
                        worked_days_map[name].append(day_idx)

                for qreq in config.qualification_requirements:
                    if not qreq.applies_to_shift(shift_type):
                        continue
                    qual_count = 0
                    for name in assigned_list:
                        if doctor_map[name].has_qualification(qreq.qualification):
                            qual_count += 1
                    self.assertGreaterEqual(
                        qual_count,
                        qreq.min_count,
                        "Nedostatek atestace {0} v den {1} ({2}).".format(
                            qreq.qualification, day_idx, shift_type
                        ),
                    )

                assigned_set = set(assigned_list)
                for rule in config.pair_rules:
                    if not rule.applies_on_weekday(weekday):
                        continue
                    if rule.doctor_a not in assigned_set:
                        continue
                    if rule.rule_type == "NEVER_TOGETHER":
                        for target in rule.target_doctors:
                            self.assertNotIn(
                                target,
                                assigned_set,
                                "Porušeno NEVER_TOGETHER: {0} a {1} den {2}.".format(
                                    rule.doctor_a, target, day_idx
                                ),
                            )
                    elif rule.rule_type == "TOGETHER_WITH_ANY":
                        has_partner = any(target in assigned_set for target in rule.target_doctors)
                        self.assertTrue(
                            has_partner,
                            "Porušeno TOGETHER_WITH_ANY pro {0} den {1}.".format(rule.doctor_a, day_idx),
                        )

            prev_night_set = night_set

        self.assertEqual(result.preference_score, expected_pref_score)

        full_weeks = config.days_count // 7
        for doctor in config.doctors:
            name = doctor.name
            total = total_counts[name]
            self.assertGreaterEqual(total, doctor.min_shifts_total)
            if doctor.max_shifts_total is not None:
                self.assertLessEqual(total, doctor.max_shifts_total)

            for week_idx in range(full_weeks):
                w_total = total_counts_week.get((name, week_idx), 0)
                w_day = day_counts_week.get((name, week_idx), 0)
                w_night = night_counts_week.get((name, week_idx), 0)
                self.assertGreaterEqual(w_total, doctor.min_shifts_per_week)
                if doctor.max_shifts_per_week is not None:
                    self.assertLessEqual(w_total, doctor.max_shifts_per_week)
                self.assertGreaterEqual(w_day, doctor.min_day_shifts_per_week)
                self.assertGreaterEqual(w_night, doctor.min_night_shifts_per_week)

            if doctor.max_consecutive_days is not None:
                streak = 0
                prev_day = -2
                for worked_day in worked_days_map[name]:
                    if worked_day == prev_day + 1:
                        streak += 1
                    else:
                        streak = 1
                    self.assertLessEqual(streak, doctor.max_consecutive_days)
                    prev_day = worked_day

            if doctor.max_consecutive_nights is not None:
                streak = 0
                prev_night_day = -2
                for night_day in worked_nights_map[name]:
                    if night_day == prev_night_day + 1:
                        streak += 1
                    else:
                        streak = 1
                    self.assertLessEqual(streak, doctor.max_consecutive_nights)
                    prev_night_day = night_day

    def test_vo1_simple_planning(self):
        """VO1 must produce exactly 4 unique valid schedules."""
        config = self._load_scenario("vo1_jednoduchy.json")
        warnings = RuleValidator(config).validate_configuration()
        self.assertEqual(warnings, [])

        status, results = self._run_engine_until_done(config)
        self.assertEqual(status.state, "FINISHED")
        self.assertEqual(status.found_count, 4)
        self.assertEqual(len(results), 4)

        parallel_sigs = [self._schedule_signature(r) for r in results]
        self.assertEqual(len(set(parallel_sigs)), 4)

        single_total, single_results = solve_single_process(config)
        self.assertEqual(single_total, 4)
        single_sigs = set(self._schedule_signature(r) for r in single_results)
        self.assertEqual(set(parallel_sigs), single_sigs)

        for result in results:
            self._assert_valid_schedule(config, result)

    def test_vt2_availability_parallel_parity_and_rules(self):
        """VT2 parallel spawn must match single-process counts and enforce all 7-day rules."""
        full_config = self._load_scenario("vt2_dostupnost.json")
        self.assertEqual(RuleValidator(full_config).validate_configuration(), [])

        # Full exhaustive parity on a 2-day slice (25 schedules < 200 cap) checks set equality.
        slice_2d_dict = full_config.to_dict()
        slice_2d_dict["days_count"] = 2
        slice_2d_dict["worker_count"] = 4
        slice_2d_dict["search_mode"] = MODE_UNLIMITED
        for doc_dict in slice_2d_dict["doctors"]:
            doc_dict["schedule_grid"] = doc_dict["schedule_grid"][:2]
        config_2d = HospitalConfig.from_dict(slice_2d_dict)

        status_2d, results_2d = self._run_engine_until_done(config_2d)
        single_2d_count, single_2d_results = solve_single_process(config_2d)
        self.assertEqual(status_2d.state, "FINISHED")
        self.assertGreater(len(status_2d.worker_statuses), 0)
        self.assertEqual(status_2d.found_count, single_2d_count)
        self.assertEqual(len(results_2d), single_2d_count)

        sigs_2d = [self._schedule_signature(r) for r in results_2d]
        self.assertEqual(len(set(sigs_2d)), len(results_2d))
        self.assertEqual(set(sigs_2d), set(self._schedule_signature(r) for r in single_2d_results))

        # Exact parallel spawn vs single-process count parity on 4-day VT2 slice (7,612 schedules).
        slice_4d_dict = full_config.to_dict()
        slice_4d_dict["days_count"] = 4
        slice_4d_dict["worker_count"] = 4
        slice_4d_dict["search_mode"] = MODE_UNLIMITED
        for doc_dict in slice_4d_dict["doctors"]:
            doc_dict["schedule_grid"] = doc_dict["schedule_grid"][:4]
        config_4d = HospitalConfig.from_dict(slice_4d_dict)

        status_4d, results_4d = self._run_engine_until_done(config_4d, timeout_seconds=20.0)
        single_4d_count, _ = solve_single_process(config_4d)
        self.assertEqual(status_4d.state, "FINISHED")
        self.assertGreater(status_4d.total_tasks, 0)
        self.assertEqual(len(status_4d.worker_statuses), 4)
        self.assertTrue(any(w.get("pid", 0) > 0 for w in status_4d.worker_statuses))
        self.assertEqual(single_4d_count, 7612)
        self.assertEqual(status_4d.found_count, 7612)
        self.assertEqual(len(results_4d), 200)
        self.assertEqual(len(set(self._schedule_signature(r) for r in results_4d)), 200)
        for sample in results_4d:
            self._assert_valid_schedule(config_4d, sample)

        # Full 7-day VT2 validation using LIMIT 50 to keep the test fast and deterministic.
        limit_7d_dict = full_config.to_dict()
        limit_7d_dict["search_mode"] = MODE_LIMIT
        limit_7d_dict["solution_limit"] = 50
        config_7d_limit = HospitalConfig.from_dict(limit_7d_dict)

        status_7d, results_7d = self._run_engine_until_done(config_7d_limit, timeout_seconds=10.0)
        self.assertEqual(status_7d.state, "FINISHED")
        self.assertEqual(status_7d.found_count, 50)
        self.assertEqual(len(results_7d), 50)
        self.assertEqual(len(set(self._schedule_signature(r) for r in results_7d)), 50)

        for res in results_7d:
            self._assert_valid_schedule(config_7d_limit, res)
            for day_idx in (0, 2):
                self.assertNotIn("Adam", res.assignments[day_idx][SHIFT_DAY])
                self.assertNotIn("Adam", res.assignments[day_idx][SHIFT_NIGHT])
            for day_idx in (5, 6):
                self.assertNotIn("Barbora", res.assignments[day_idx][SHIFT_DAY])
                self.assertNotIn("Barbora", res.assignments[day_idx][SHIFT_NIGHT])
            for day_idx in range(7):
                self.assertNotIn("Cyril", res.assignments[day_idx][SHIFT_DAY])
            self.assertGreaterEqual(res.get_total_shifts("David"), 2)
            self.assertLessEqual(res.get_total_shifts("Eva"), 3)

        # Full 7-day VT2 UNLIMITED must complete quickly and match exact 4,066,278 count.
        started = time.monotonic()
        status_full, results_full = self._run_engine_until_done(full_config, timeout_seconds=5.0)
        elapsed_full = time.monotonic() - started
        single_full_count, _ = solve_single_process(full_config)
        self.assertLess(elapsed_full, 5.0, "VT2 UNLIMITED trval příliš dlouho: " + str(elapsed_full))
        self.assertEqual(status_full.state, "FINISHED")
        self.assertEqual(single_full_count, 4066278)
        self.assertEqual(status_full.found_count, 4066278)
        self.assertEqual(len(results_full), 200)
        self.assertEqual(len(set(self._schedule_signature(r) for r in results_full)), 200)
        for res in results_full:
            self._assert_valid_schedule(full_config, res)

    def test_vu3_qualifications_and_pair_rules(self):
        """VU3 must return 10 distinct schedules satisfying every surgery/pair/availability rule."""
        config = self._load_scenario("vu3_chirurgie.json")
        self.assertEqual(RuleValidator(config).validate_configuration(), [])

        status, results = self._run_engine_until_done(config, timeout_seconds=15.0)
        self.assertEqual(status.state, "FINISHED")
        self.assertEqual(status.found_count, 10)
        self.assertEqual(len(results), 10)

        sigs = [self._schedule_signature(r) for r in results]
        self.assertEqual(len(set(sigs)), 10)

        surgeons = set(["Adam", "Barbora", "Cyril", "Gabriela"])
        for result in results:
            self._assert_valid_schedule(config, result)
            prev_gab_night = False
            for day_idx in range(7):
                day_docs = set(result.assignments[day_idx][SHIFT_DAY])
                night_docs = set(result.assignments[day_idx][SHIFT_NIGHT])

                self.assertGreaterEqual(len(day_docs & surgeons), 1)
                self.assertGreaterEqual(len(night_docs & surgeons), 1)

                for shift_docs in (day_docs, night_docs):
                    if "David" in shift_docs:
                        self.assertTrue("Adam" in shift_docs or "Gabriela" in shift_docs)
                    self.assertFalse("Barbora" in shift_docs and "Cyril" in shift_docs)

                self.assertNotIn("Hana", night_docs)
                if day_idx in (1, 3):
                    self.assertNotIn("Eva", day_docs)
                    self.assertNotIn("Eva", night_docs)
                if day_idx in (5, 6):
                    self.assertNotIn("Filip", day_docs)
                    self.assertNotIn("Filip", night_docs)

                gab_night = "Gabriela" in night_docs
                self.assertFalse(prev_gab_night and gab_night)
                prev_gab_night = gab_night

    def test_o4v_four_weeks_within_budget(self):
        """O4V must return 1 valid 28-day schedule in under 8 seconds with all rules met."""
        config = self._load_scenario("o4v_ctyri_tydny.json")

        started = time.monotonic()
        status, results = self._run_engine_until_done(config, timeout_seconds=15.0)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 8.0, "O4V výpočet trval příliš dlouho: " + str(elapsed))
        self.assertEqual(status.state, "FINISHED")
        self.assertEqual(status.found_count, 1)
        self.assertEqual(len(results), 1)

        result = results[0]
        self._assert_valid_schedule(config, result)

        # Explicit checks for O4V multi-week rule transitions.
        for day_idx in range(7, 14):
            self.assertNotIn("Adam", result.assignments[day_idx][SHIFT_DAY])
            self.assertNotIn("Adam", result.assignments[day_idx][SHIFT_NIGHT])

        for day_idx in (0, 7, 14):
            self.assertNotIn("Barbora", result.assignments[day_idx][SHIFT_DAY])
            self.assertNotIn("Barbora", result.assignments[day_idx][SHIFT_NIGHT])

        for day_idx in range(14):
            self.assertNotIn("Cyril", result.assignments[day_idx][SHIFT_NIGHT])

        self.assertLessEqual(result.get_total_shifts("David"), 8)

        for day_idx in range(28):
            if day_idx % 7 < 5:
                for shift_type in (SHIFT_DAY, SHIFT_NIGHT):
                    shift_docs = set(result.assignments[day_idx][shift_type])
                    self.assertFalse("Eva" in shift_docs and "Filip" in shift_docs)

        gab_streak = 0
        for day_idx in range(28):
            worked = (
                "Gabriela" in result.assignments[day_idx][SHIFT_DAY]
                or "Gabriela" in result.assignments[day_idx][SHIFT_NIGHT]
            )
            gab_streak = gab_streak + 1 if worked else 0
            self.assertLessEqual(gab_streak, 3)

        for week_idx in range(4):
            hana_day_shifts = 0
            for day_idx in range(week_idx * 7, (week_idx + 1) * 7):
                if "Hana" in result.assignments[day_idx][SHIFT_DAY]:
                    hana_day_shifts += 1
            self.assertGreaterEqual(hana_day_shifts, 1)

        expected_pref = 0
        for day_idx in range(28):
            if "Ivan" in result.assignments[day_idx][SHIFT_NIGHT]:
                expected_pref += 1
            if "Jana" in result.assignments[day_idx][SHIFT_DAY]:
                expected_pref += 1
        self.assertEqual(result.preference_score, expected_pref)

    def test_r5x_shortage_warning_and_zero_solutions(self):
        """R5X must detect Friday staffing shortage before search and produce 0 schedules."""
        config = self._load_scenario("r5x_nedostatek.json")
        warnings = RuleValidator(config).validate_configuration()
        self.assertGreater(len(warnings), 0)
        has_friday_warning = any(("Pátek" in w or "Den 5" in w) for w in warnings)
        self.assertTrue(has_friday_warning, "Chybí varování pro Pátek: " + str(warnings))

        status, results = self._run_engine_until_done(config, timeout_seconds=10.0)
        self.assertEqual(status.state, "FINISHED")
        self.assertEqual(status.found_count, 0)
        self.assertEqual(len(results), 0)
        self.assertGreater(len(status.warnings), 0)

    def test_default_config_valid_and_solvable(self):
        """default_config.json must load cleanly, pass validation, and produce valid schedules."""
        default_path = os.path.join(PROJECT_ROOT, "config", "default_config.json")
        config = ConfigLoader.load_from_file(default_path)
        self.assertEqual(RuleValidator(config).validate_configuration(), [])

        status, results = self._run_engine_until_done(config, timeout_seconds=10.0)
        self.assertEqual(status.state, "FINISHED")
        self.assertEqual(status.found_count, config.solution_limit)
        self.assertEqual(len(results), config.solution_limit)
        for result in results:
            self._assert_valid_schedule(config, result)


if __name__ == "__main__":
    unittest.main()
