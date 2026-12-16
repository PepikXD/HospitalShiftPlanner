"""Pracovní proces (worker) pro paralelní vyhledávání rozpisů v režimu spawn."""

import os
import queue

from models.hospital_config import HospitalConfig, MODE_LIMIT
from solver.rule_validator import RuleValidator
from utils.activity_logger import ActivityLogger


WORKER_STATE_IDLE = 0
WORKER_STATE_WORKING = 1
WORKER_STATE_PAUSED = 2
WORKER_STATE_FINISHED = 3
WORKER_STATE_STOPPED = 4

MAX_STORED_RESULTS = 200
BATCH_FLUSH_SIZE = 4096


def run_worker_loop(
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
    shared_stored_count=None,
    shared_completed_tasks=None,
):
    """Hlavní smyčka worker procesu zpracovávající prefixové úlohy z fronty."""
    actor_name = "worker-" + str(worker_id)
    worker_pids[worker_id] = os.getpid()
    worker_states[worker_id] = WORKER_STATE_IDLE
    worker_tasks[worker_id] = -1

    ActivityLogger.write_event(
        log_path,
        log_lock,
        "WORKER_STARTED",
        actor_name,
        {"worker_id": worker_id},
    )

    stored_counter = shared_stored_count if shared_stored_count is not None else shared_found_count
    config = HospitalConfig.from_dict(config_dict)
    validator = RuleValidator(config)

    is_limit_mode = (config.search_mode == MODE_LIMIT)
    solution_limit = config.solution_limit
    if is_limit_mode:
        max_to_store = min(solution_limit, 1000) if solution_limit > 0 else 0
    else:
        max_to_store = MAX_STORED_RESULTS

    local_explored_base = 0
    local_found_total_holder = [0]
    local_batch_holder = [0]
    storage_full_holder = [not is_limit_mode and max_to_store <= 0]
    current_task_holder = [-1]
    worker_memo = {}

    def flush_found_batch():
        """Bezpečně přičte dávkově napočítané výsledky do sdíleného čítače."""
        batch = local_batch_holder[0]
        if batch <= 0:
            return
        with counter_lock:
            shared_found_count.value += batch
        local_batch_holder[0] = 0
        worker_found[worker_id] = local_found_total_holder[0]

    def wait_if_paused():
        """Pozastaví worker při shozeném resume_event a zaznamená událost do logu."""
        if stop_event.is_set():
            flush_found_batch()
            return False
        if not resume_event.is_set():
            flush_found_batch()
            prev_state = worker_states[worker_id]
            worker_states[worker_id] = WORKER_STATE_PAUSED
            ActivityLogger.write_event(
                log_path,
                log_lock,
                "PAUSED",
                actor_name,
                {"task_id": current_task_holder[0]},
            )
            while not resume_event.is_set():
                if stop_event.is_set():
                    return False
                resume_event.wait(timeout=0.1)
            worker_states[worker_id] = prev_state
            ActivityLogger.write_event(
                log_path,
                log_lock,
                "RESUMED",
                actor_name,
                {"task_id": current_task_holder[0]},
            )
        return not stop_event.is_set()

    try:
        while not stop_event.is_set():
            if not wait_if_paused():
                break

            try:
                item = task_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if item is None:
                break

            task_id, next_slot, prefix_slots = item
            current_task_holder[0] = task_id
            worker_tasks[worker_id] = task_id
            worker_states[worker_id] = WORKER_STATE_WORKING

            ActivityLogger.write_event(
                log_path,
                log_lock,
                "TASK_CLAIMED",
                actor_name,
                {"task_id": task_id, "next_slot": next_slot},
            )

            def on_node_visited(task_nodes):
                """Pravidelně kontroluje stop/pause signály a hlásí počet prohledaných větví."""
                worker_explored[worker_id] = local_explored_base + task_nodes
                if stop_event.is_set():
                    flush_found_batch()
                    return False
                if not resume_event.is_set():
                    return wait_if_paused()
                return True

            def on_batch_found(batch_cnt):
                """Započítá dávku nalezených rozpisů z memoizace nebo posledního slotu."""
                local_found_total_holder[0] += batch_cnt
                local_batch_holder[0] += batch_cnt
                if local_batch_holder[0] >= BATCH_FLUSH_SIZE:
                    flush_found_batch()
                    if stop_event.is_set():
                        return False
                return True

            def is_counting_only():
                """Vrací True, jakmile je v režimu UNLIMITED/TIMEOUT naplněn limit vzorků."""
                return (not is_limit_mode) and storage_full_holder[0]

            def on_solution(state):
                """Započítá nalezený rozpis; ukládá a loguje pouze omezený počet vzorků."""
                if not is_limit_mode and storage_full_holder[0]:
                    local_found_total_holder[0] += 1
                    local_batch_holder[0] += 1
                    if local_batch_holder[0] >= BATCH_FLUSH_SIZE:
                        flush_found_batch()
                        if stop_event.is_set():
                            return False
                    return True

                should_store = False
                global_found = 0
                limit_reached = False

                with counter_lock:
                    if is_limit_mode and shared_found_count.value >= solution_limit:
                        stop_event.set()
                        return False

                    shared_found_count.value += 1
                    global_found = shared_found_count.value
                    local_found_total_holder[0] += 1
                    worker_found[worker_id] = local_found_total_holder[0]

                    if stored_counter.value < max_to_store:
                        stored_counter.value += 1
                        should_store = True
                        if not is_limit_mode and stored_counter.value >= max_to_store:
                            storage_full_holder[0] = True
                    elif not is_limit_mode:
                        storage_full_holder[0] = True

                    if is_limit_mode and global_found >= solution_limit:
                        stop_event.set()
                        limit_reached = True

                if should_store:
                    result = validator.build_schedule_result(
                        state.slot_assignments,
                        state.pref_score,
                    )
                    result_queue.put(result.to_dict())
                    ActivityLogger.write_event(
                        log_path,
                        log_lock,
                        "SOLUTION_FOUND",
                        actor_name,
                        {
                            "task_id": task_id,
                            "global_found": global_found,
                            "preference_score": state.pref_score,
                        },
                        sync=False,
                    )

                return not limit_reached

            task_explored = 0
            try:
                task_explored = validator.solve_from_prefix(
                    prefix_slots,
                    next_slot,
                    on_solution,
                    on_node_visited=on_node_visited,
                    on_batch_found=on_batch_found,
                    is_counting_only=is_counting_only,
                    memo=worker_memo,
                )
            finally:
                flush_found_batch()
                local_explored_base += task_explored
                worker_explored[worker_id] = local_explored_base
                worker_found[worker_id] = local_found_total_holder[0]

            ActivityLogger.write_event(
                log_path,
                log_lock,
                "TASK_FINISHED",
                actor_name,
                {
                    "task_id": task_id,
                    "explored_branches": task_explored,
                    "worker_found_total": local_found_total_holder[0],
                    "stopped_early": bool(stop_event.is_set()),
                },
            )
            if shared_completed_tasks is not None:
                with counter_lock:
                    shared_completed_tasks.value += 1

            current_task_holder[0] = -1
            worker_tasks[worker_id] = -1

        final_state = WORKER_STATE_STOPPED if stop_event.is_set() else WORKER_STATE_FINISHED
        worker_states[worker_id] = final_state
        worker_tasks[worker_id] = -1
        ActivityLogger.write_event(
            log_path,
            log_lock,
            "WORKER_EXITED",
            actor_name,
            {
                "worker_id": worker_id,
                "final_state": final_state,
                "found_total": local_found_total_holder[0],
                "explored_branches": local_explored_base,
            },
        )
    except Exception as exc:
        flush_found_batch()
        worker_states[worker_id] = WORKER_STATE_STOPPED
        ActivityLogger.write_event(
            log_path,
            log_lock,
            "WORKER_ERROR",
            actor_name,
            {"error": str(exc)},
        )
    finally:
        flush_found_batch()
        try:
            result_queue.close()
            result_queue.join_thread()
        except Exception:
            pass
