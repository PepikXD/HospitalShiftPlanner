"""Generátor disjunktních prefixů pro rozdělení vyhledávacího stromu mezi procesy."""

from models.hospital_config import HospitalConfig
from solver.rule_validator import RuleValidator


class PrefixGenerator:
    """Rozděluje horní patra vyhledávacího stromu na disjunktní podúlohy."""

    @staticmethod
    def generate_prefixes(config_dict, target_prefix_count=16):
        """Vytvoří seznam disjunktních prefixů a případných přímých kompletních řešení."""
        if isinstance(config_dict, HospitalConfig):
            config = config_dict
        else:
            config = HospitalConfig.from_dict(config_dict)

        validator = RuleValidator(config)
        if validator.has_structural_impossibility():
            return ([], [])

        total_slots = validator.total_slots
        max_depth = min(4, total_slots)
        target_count = max(1, int(target_prefix_count))

        frontier = [()]
        current_depth = 0

        for slot_idx in range(max_depth):
            next_frontier = []
            for prefix in frontier:
                state = validator.create_initial_state()
                prefix_valid = True
                for prev_slot in range(slot_idx):
                    prev_combo = prefix[prev_slot]
                    if not validator.can_place_combo(state, prev_slot, prev_combo):
                        prefix_valid = False
                        break
                    validator.apply_combo(state, prev_slot, prev_combo)
                    if not validator.can_finish_from(state, prev_slot):
                        prefix_valid = False
                        break

                if not prefix_valid:
                    continue

                candidates = validator.get_candidate_combos(state, slot_idx)
                for combo in candidates:
                    if not validator.use_smart_ordering:
                        if not validator.can_place_combo(state, slot_idx, combo):
                            continue
                    saved = validator.apply_combo(state, slot_idx, combo)
                    if validator.can_finish_from(state, slot_idx):
                        next_frontier.append(prefix + (combo,))
                    validator.undo_combo(state, slot_idx, combo, saved)

            frontier = next_frontier
            current_depth = slot_idx + 1

            if not frontier:
                return ([], [])
            if current_depth == total_slots:
                break
            if len(frontier) >= target_count:
                break

        # Pokud jsme došli až do listů stromu, vrátíme přímá řešení bez spouštění workerů.
        if current_depth == total_slots:
            direct_solutions = []
            for prefix in frontier:
                state = validator.create_initial_state()
                ok = True
                for s_idx in range(total_slots):
                    combo = prefix[s_idx]
                    if not validator.can_place_combo(state, s_idx, combo):
                        ok = False
                        break
                    validator.apply_combo(state, s_idx, combo)
                if ok and validator.is_complete_state_valid(state):
                    direct_solutions.append(
                        validator.build_schedule_result(state.slot_assignments, state.pref_score)
                    )
            return ([], direct_solutions)

        prefixes_list = []
        for task_id, prefix in enumerate(frontier):
            prefixes_list.append((task_id, current_depth, prefix))

        return (prefixes_list, [])
