"""Paralelní plánovací engine využívající procesy v režimu spawn a sdílenou frontu úloh."""

import multiprocessing
import queue
import threading
import time

from models.hospital_config import HospitalConfig, MODE_LIMIT, MODE_TIMEOUT
from models.schedule_result import EngineStatus, ScheduleResult
from solver.prefix_generator import PrefixGenerator
from solver.rule_validator import RuleValidator
from solver.worker_process import (
    MAX_STORED_RESULTS,
    WORKER_STATE_FINISHED,
    WORKER_STATE_IDLE,
    WORKER_STATE_PAUSED,
    WORKER_STATE_STOPPED,
    WORKER_STATE_WORKING,
    run_worker_loop,
)
from utils.activity_logger import ActivityLogger


WORKER_STATE_NAMES = {
    WORKER_STATE_IDLE: "IDLE",
    WORKER_STATE_WORKING: "WORKING",
    WORKER_STATE_PAUSED: "PAUSED",
    WORKER_STATE_FINISHED: "FINISHED",
    WORKER_STATE_STOPPED: "STOPPED",
}


def solve_single_process(config, max_stored_results=MAX_STORED_RESULTS):
    """Spustí jednovláknový výpočet a vrátí (celkem_nalezeno, vzorky_rozpisů)."""
    if isinstance(config, dict):
        parsed_config = HospitalConfig.from_dict(config)
    else:
        parsed_config = config
    validator = RuleValidator(parsed_config)
    return validator.solve_single_process(max_stored_results=max_stored_results)


class SchedulerEngine:
    """Řídí životní cyklus paralelního výpočtu rozpisů bez závislosti na GUI."""

    def __init__(self, logs_dir=None):
        """Inicializuje engine do klidového stavu IDLE bez spuštění výpočtu."""
        self.logs_dir = logs_dir
        # Režim spawn zaručuje stejné chování na Linuxu i na školních Windows PC.
        self.mp_ctx = multiprocessing.get_context("spawn")
        self._state_lock = threading.Lock()

        self._state = "IDLE"
        self._last_config = None
        self._results = []
        self._warnings = []
        self._error_message = ""
        self._log_file_path = ""

        self._start_time = 0.0
        self._end_time = None
        self._paused_duration = 0.0
        self._pause_started_at = None

        self._total_tasks = 0
        self._completed_tasks = 0
        self._direct_found_count = 0
        self._stop_reason = None
        self._run_id = 0

        self._processes = []
        self._task_queue = None
        self._result_queue = None
        self._resume_event = None
        self._stop_event = None
        self._shared_found_count = None
        self._shared_stored_count = None
        self._shared_completed_tasks = None
        self._counter_lock = None
        self._log_lock = None

        self._worker_states = None
        self._worker_pids = None
        self._worker_tasks = None
        self._worker_explored = None
        self._worker_found = None
        self._monitor_thread = None

    @staticmethod
    def solve_single_process(config, max_stored_results=MAX_STORED_RESULTS):
        """Pomocná statická metoda pro jednovláknové ověření správnosti výsledků."""
        return solve_single_process(config, max_stored_results=max_stored_results)

    def start(self, config):
        """Validuje konfiguraci, vytvoří prefixové úlohy a spustí paralelní výpočet."""
        if isinstance(config, dict):
            config_copy = HospitalConfig.from_dict(config)
        else:
            config_copy = HospitalConfig.from_dict(config.to_dict())

        # Pokud běží předchozí výpočet, nejprve jej bezpečně uklidíme.
        if self.get_status().state in ("RUNNING", "PAUSED"):
            self.shutdown_immediately()

        validator = RuleValidator(config_copy)
        warnings = validator.validate_configuration()
        log_path = ActivityLogger.create_log_path(logs_dir=self.logs_dir)
        log_lock = self.mp_ctx.Lock()

        ActivityLogger.write_event(
            log_path,
            log_lock,
            "RUN_STARTED",
            "engine",
            {
                "hospital_name": config_copy.hospital_name,
                "days_count": config_copy.days_count,
                "worker_count": config_copy.worker_count,
                "search_mode": config_copy.search_mode,
                "solution_limit": config_copy.solution_limit,
                "timeout_seconds": config_copy.timeout_seconds,
                "warnings_count": len(warnings),
            },
        )

        config_dict = config_copy.to_dict()
        target_prefixes = max(config_copy.worker_count * 4, 8)
        prefixes, direct_solutions = PrefixGenerator.generate_prefixes(
            config_dict,
            target_prefix_count=target_prefixes,
        )

        is_limit_mode = (config_copy.search_mode == MODE_LIMIT)
        if is_limit_mode:
            limit_val = max(0, config_copy.solution_limit)
            direct_solutions = direct_solutions[:limit_val]
            max_to_store = min(limit_val, 1000)
        else:
            max_to_store = MAX_STORED_RESULTS

        stored_direct = direct_solutions[:max_to_store]
        for idx, direct_result in enumerate(stored_direct):
            ActivityLogger.write_event(
                log_path,
                log_lock,
                "SOLUTION_FOUND",
                "engine",
                {
                    "global_found": idx + 1,
                    "preference_score": direct_result.preference_score,
                    "direct": True,
                },
            )

        limit_already_met = is_limit_mode and len(direct_solutions) >= config_copy.solution_limit
        if len(prefixes) == 0 or limit_already_met:
            now = time.monotonic()
            with self._state_lock:
                self._run_id += 1
                self._last_config = config_copy
                self._warnings = list(warnings)
                self._results = list(stored_direct)
                self._direct_found_count = len(direct_solutions)
                self._error_message = ""
                self._log_file_path = log_path
                self._total_tasks = 0
                self._completed_tasks = 0
                self._start_time = now
                self._end_time = now
                self._paused_duration = 0.0
                self._pause_started_at = None
                self._stop_reason = None
                self._state = "FINISHED"
                self._clear_ipc_handles_locked()

            ActivityLogger.write_event(
                log_path,
                log_lock,
                "RUN_FINISHED",
                "engine",
                {
                    "final_state": "FINISHED",
                    "found_count": len(direct_solutions),
                    "total_tasks": 0,
                },
            )
            return

        worker_count = max(1, int(config_copy.worker_count))
        task_queue = self.mp_ctx.Queue()
        result_queue = self.mp_ctx.Queue()
        resume_event = self.mp_ctx.Event()
        resume_event.set()
        stop_event = self.mp_ctx.Event()

        shared_found_count = self.mp_ctx.Value("i", len(direct_solutions))
        shared_stored_count = self.mp_ctx.Value("i", len(stored_direct))
        shared_completed_tasks = self.mp_ctx.Value("i", 0)
        counter_lock = self.mp_ctx.Lock()

        worker_states = self.mp_ctx.Array("i", worker_count)
        worker_pids = self.mp_ctx.Array("i", worker_count)
        worker_tasks = self.mp_ctx.Array("i", worker_count)
        worker_explored = self.mp_ctx.Array("i", worker_count)
        worker_found = self.mp_ctx.Array("i", worker_count)
        for i in range(worker_count):
            worker_tasks[i] = -1

        for prefix_item in prefixes:
            task_queue.put(prefix_item)
        for _ in range(worker_count):
            task_queue.put(None)

        processes = []
        now = time.monotonic()
        with self._state_lock:
            self._run_id += 1
            current_run_id = self._run_id
            self._last_config = config_copy
            self._warnings = list(warnings)
            self._results = list(stored_direct)
            self._direct_found_count = len(direct_solutions)
            self._error_message = ""
            self._log_file_path = log_path
            self._total_tasks = len(prefixes)
            self._completed_tasks = 0
            self._start_time = now
            self._end_time = None
            self._paused_duration = 0.0
            self._pause_started_at = None
            self._stop_reason = None
            self._state = "RUNNING"

            self._task_queue = task_queue
            self._result_queue = result_queue
            self._resume_event = resume_event
            self._stop_event = stop_event
            self._shared_found_count = shared_found_count
            self._shared_stored_count = shared_stored_count
            self._shared_completed_tasks = shared_completed_tasks
            self._counter_lock = counter_lock
            self._log_lock = log_lock
            self._worker_states = worker_states
            self._worker_pids = worker_pids
            self._worker_tasks = worker_tasks
            self._worker_explored = worker_explored
            self._worker_found = worker_found
            self._processes = processes

        try:
            for worker_id in range(worker_count):
                proc = self.mp_ctx.Process(
                    target=run_worker_loop,
                    args=(
                        worker_id,
                        config_dict,
                        task_queue,
                        result_queue,
                        resume_event,
                        stop_event,
                        shared_found_count,
                        counter_lock,
                        worker_states,
                        worker_pids,
                        worker_tasks,
                        worker_explored,
                        worker_found,
                        log_path,
                        log_lock,
                        shared_stored_count,
                        shared_completed_tasks,
                    ),
                    daemon=True,
                )
                proc.start()
                processes.append(proc)

            monitor = threading.Thread(
                target=self._monitor_loop,
                args=(current_run_id,),
                daemon=True,
            )
            with self._state_lock:
                self._monitor_thread = monitor
            monitor.start()
        except Exception as exc:
            stop_event.set()
            resume_event.set()
            for proc in processes:
                if proc.is_alive():
                    proc.terminate()
                proc.join(timeout=1.0)
            with self._state_lock:
                self._state = "ERROR"
                self._error_message = str(exc)
                self._end_time = time.monotonic()
            ActivityLogger.write_event(
                log_path,
                log_lock,
                "RUN_ERROR",
                "engine",
                {"error": str(exc)},
            )
            raise

    def _clear_ipc_handles_locked(self):
        """Uvolní reference na IPC primitiva po ukončení nebo při přímém výsledku."""
        self._processes = []
        self._task_queue = None
        self._result_queue = None
        self._resume_event = None
        self._stop_event = None
        self._shared_found_count = None
        self._shared_stored_count = None
        self._shared_completed_tasks = None
        self._counter_lock = None
        self._log_lock = None
        self._worker_states = None
        self._worker_pids = None
        self._worker_tasks = None
        self._worker_explored = None
        self._worker_found = None
        self._monitor_thread = None

    def _drain_result_queue(self, result_queue, run_id, max_items=200):
        """Vyzvedne dostupné rozpisy z fronty výsledků a uloží je pod zámkem."""
        if result_queue is None:
            return
        drained = []
        count = 0
        while max_items is None or count < max_items:
            try:
                item = result_queue.get_nowait()
                drained.append(ScheduleResult.from_dict(item))
                count += 1
            except queue.Empty:
                break
            except (EOFError, OSError, ValueError):
                break

        if drained:
            with self._state_lock:
                if self._run_id == run_id:
                    self._results.extend(drained)

    def _monitor_loop(self, run_id):
        """Sleduje frontu výsledků, timeout a ukončení všech worker procesů."""
        with self._state_lock:
            if self._run_id != run_id:
                return
            result_queue = self._result_queue
            task_queue = self._task_queue
            processes = list(self._processes)
            stop_event = self._stop_event
            resume_event = self._resume_event
            config_copy = self._last_config
            log_path = self._log_file_path
            log_lock = self._log_lock
            shared_found_count = self._shared_found_count
            shared_completed_tasks = self._shared_completed_tasks
            total_tasks = self._total_tasks

        while True:
            with self._state_lock:
                if self._run_id != run_id:
                    return
                current_state = self._state
                elapsed_active = time.monotonic() - self._start_time - self._paused_duration

            self._drain_result_queue(result_queue, run_id, max_items=200)

            if (
                config_copy is not None
                and config_copy.search_mode == MODE_TIMEOUT
                and current_state == "RUNNING"
                and elapsed_active >= config_copy.timeout_seconds
            ):
                with self._state_lock:
                    if self._run_id == run_id and self._stop_reason is None:
                        self._stop_reason = "TIMEOUT"
                stop_event.set()
                resume_event.set()

            any_alive = False
            for proc in processes:
                if proc.is_alive():
                    any_alive = True
                    break

            if not any_alive:
                for proc in processes:
                    try:
                        proc.join(timeout=0.5)
                    except Exception:
                        pass

                self._drain_result_queue(result_queue, run_id, max_items=None)

                unexpected_exit = None
                for proc in processes:
                    if proc.exitcode not in (0, None):
                        unexpected_exit = proc.exitcode
                        break

                final_state = "FINISHED"
                final_found = 0
                final_completed = 0
                with self._state_lock:
                    if self._run_id != run_id:
                        return
                    if self._stop_reason == "TIMEOUT":
                        final_state = "TIMEOUT"
                    elif self._stop_reason == "STOPPED":
                        final_state = "STOPPED"
                    elif unexpected_exit is not None and not stop_event.is_set():
                        final_state = "ERROR"
                        self._error_message = "Worker proces skončil neočekávaně s kódem " + str(unexpected_exit)
                    if self._pause_started_at is not None:
                        self._paused_duration += time.monotonic() - self._pause_started_at
                        self._pause_started_at = None
                    self._end_time = time.monotonic()
                    self._state = final_state
                    if shared_found_count is not None:
                        final_found = max(shared_found_count.value, len(self._results))
                    else:
                        final_found = len(self._results)
                    if shared_completed_tasks is not None:
                        final_completed = shared_completed_tasks.value
                        self._completed_tasks = final_completed

                if log_path:
                    ActivityLogger.write_event(
                        log_path,
                        log_lock,
                        "RUN_FINISHED",
                        "engine",
                        {
                            "final_state": final_state,
                            "found_count": final_found,
                            "completed_tasks": final_completed,
                            "total_tasks": total_tasks,
                        },
                    )

                for q in (task_queue, result_queue):
                    if q is not None:
                        try:
                            q.close()
                            q.cancel_join_thread()
                        except Exception:
                            pass
                break

            time.sleep(0.05)

    def pause(self):
        """Pozastaví běžící výpočet shozením sdíleného resume_event."""
        log_path = ""
        log_lock = None
        with self._state_lock:
            if self._state != "RUNNING":
                return
            if self._resume_event is not None:
                self._resume_event.clear()
            self._state = "PAUSED"
            self._pause_started_at = time.monotonic()
            log_path = self._log_file_path
            log_lock = self._log_lock

        if log_path:
            ActivityLogger.write_event(log_path, log_lock, "RUN_PAUSED", "engine", {})

    def resume(self):
        """Obnoví pozastavený výpočet nastavením resume_event."""
        log_path = ""
        log_lock = None
        with self._state_lock:
            if self._state != "PAUSED":
                return
            if self._pause_started_at is not None:
                self._paused_duration += time.monotonic() - self._pause_started_at
                self._pause_started_at = None
            if self._resume_event is not None:
                self._resume_event.set()
            self._state = "RUNNING"
            log_path = self._log_file_path
            log_lock = self._log_lock

        if log_path:
            ActivityLogger.write_event(log_path, log_lock, "RUN_RESUMED", "engine", {})

    def stop(self):
        """Požádá všechny workery o řízené zastavení a počká na jejich doběh."""
        stop_event = None
        resume_event = None
        monitor = None
        with self._state_lock:
            if self._state not in ("RUNNING", "PAUSED"):
                return
            self._stop_reason = "STOPPED"
            if self._pause_started_at is not None:
                self._paused_duration += time.monotonic() - self._pause_started_at
                self._pause_started_at = None
            stop_event = self._stop_event
            resume_event = self._resume_event
            monitor = self._monitor_thread

        if stop_event is not None:
            stop_event.set()
        if resume_event is not None:
            resume_event.set()

        if monitor is not None and monitor.is_alive():
            monitor.join(timeout=2.0)
            if monitor.is_alive():
                self.shutdown_immediately()

    def restart(self, new_config=None):
        """Ukončí stávající výpočet a spustí nový s novou nebo předchozí konfigurací."""
        with self._state_lock:
            fallback_config = self._last_config

        target_config = new_config if new_config is not None else fallback_config
        if target_config is None:
            raise ValueError("Nelze restartovat výpočet bez konfigurace.")

        self.shutdown_immediately()
        self.start(target_config)

    def shutdown_immediately(self):
        """Okamžitě ukončí všechny worker procesy, uzavře fronty a zaloguje přerušení."""
        with self._state_lock:
            self._run_id += 1
            was_active = self._state in ("RUNNING", "PAUSED")
            processes = list(self._processes)
            task_queue = self._task_queue
            result_queue = self._result_queue
            stop_event = self._stop_event
            resume_event = self._resume_event
            monitor = self._monitor_thread
            log_path = self._log_file_path
            log_lock = self._log_lock

            if was_active:
                self._stop_reason = "STOPPED"
                self._state = "STOPPED"
                if self._pause_started_at is not None:
                    self._paused_duration += time.monotonic() - self._pause_started_at
                    self._pause_started_at = None
                self._end_time = time.monotonic()

        if stop_event is not None:
            try:
                stop_event.set()
            except Exception:
                pass
        if resume_event is not None:
            try:
                resume_event.set()
            except Exception:
                pass

        for proc in processes:
            try:
                if proc.is_alive():
                    proc.terminate()
            except Exception:
                pass

        for proc in processes:
            try:
                proc.join(timeout=1.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=0.5)
            except Exception:
                pass

        for q in (task_queue, result_queue):
            if q is not None:
                try:
                    q.cancel_join_thread()
                    q.close()
                except Exception:
                    pass

        if monitor is not None and monitor.is_alive():
            try:
                monitor.join(timeout=0.5)
            except Exception:
                pass

        if was_active and log_path:
            try:
                # Všichni workeři jsou již ukončeni; nepoužíváme sdílený log_lock, aby nedošlo k uváznutí po terminate().
                ActivityLogger.write_event(log_path, None, "RUN_ABORTED", "engine", {})
            except Exception:
                pass

        with self._state_lock:
            self._processes = []
            self._task_queue = None
            self._result_queue = None
            self._monitor_thread = None

    def get_status(self):
        """Vrátí aktuální snímek stavu výpočtu EngineStatus."""
        with self._state_lock:
            state = self._state
            if state == "IDLE":
                elapsed = 0.0
            elif self._end_time is not None:
                elapsed = max(0.0, self._end_time - self._start_time - self._paused_duration)
            elif self._pause_started_at is not None:
                elapsed = max(0.0, self._pause_started_at - self._start_time - self._paused_duration)
            else:
                elapsed = max(0.0, time.monotonic() - self._start_time - self._paused_duration)

            if self._shared_found_count is not None:
                found_count = max(self._shared_found_count.value, len(self._results))
            else:
                found_count = max(self._direct_found_count, len(self._results))

            if self._shared_completed_tasks is not None:
                completed_tasks = self._shared_completed_tasks.value
            else:
                completed_tasks = self._completed_tasks

            worker_statuses = []
            explored_branches = 0
            if self._worker_states is not None:
                num_workers = len(self._worker_states)
                for i in range(num_workers):
                    w_explored = int(self._worker_explored[i])
                    explored_branches += w_explored
                    state_code = int(self._worker_states[i])
                    worker_statuses.append({
                        "worker_id": i,
                        "pid": int(self._worker_pids[i]),
                        "state": WORKER_STATE_NAMES.get(state_code, str(state_code)),
                        "task_id": int(self._worker_tasks[i]),
                        "explored_branches": w_explored,
                        "found_count": int(self._worker_found[i]),
                    })

            return EngineStatus(
                state=state,
                elapsed_seconds=elapsed,
                found_count=found_count,
                explored_branches=explored_branches,
                total_tasks=self._total_tasks,
                completed_tasks=completed_tasks,
                worker_statuses=worker_statuses,
                warnings=list(self._warnings),
                error_message=self._error_message,
                log_file_path=self._log_file_path,
            )

    def get_results(self, limit=None):
        """Vrátí seznam dosud sesbíraných objektů ScheduleResult."""
        with self._state_lock:
            if limit is None:
                return list(self._results)
            return list(self._results[:max(0, int(limit))])
