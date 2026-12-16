"""Validace pravidel nemocnice, generování kombinací směn a zpětné prohledávání."""

import itertools
import sys

from models.doctor import (
    SHIFT_DAY,
    SHIFT_NIGHT,
    STATE_AVAILABLE,
    STATE_PREFERRED,
    STATE_UNAVAILABLE,
)
from models.hospital_config import (
    MODE_LIMIT,
    MODE_UNLIMITED,
    RULE_NEVER_TOGETHER,
    RULE_TOGETHER_WITH_ANY,
)
from models.schedule_result import ScheduleResult


WEEKDAY_NAMES_CS = [
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
]


class SearchState:
    """Drží měnitelný stav přiřazení lékařů během prohledávání stromu."""

    def __init__(self, total_slots, num_doctors, num_weeks):
        """Inicializuje prázdné počty směn a návaznosti pro zadaný rozsah."""
        self.slot_assignments = [None] * total_slots
        self.total_shifts = [0] * num_doctors
        self.week_shifts = []
        self.week_day_shifts = []
        self.week_night_shifts = []
        for _ in range(num_weeks):
            self.week_shifts.append([0] * num_doctors)
            self.week_day_shifts.append([0] * num_doctors)
            self.week_night_shifts.append([0] * num_doctors)

        self.consec_days = [0] * num_doctors
        # Hodnota -2 zaručí, že den 0 nikdy nevypadá jako navazující na předchozí den.
        self.last_worked_day = [-2] * num_doctors
        self.consec_nights = [0] * num_doctors
        self.last_night_day = [-2] * num_doctors
        self.pref_score = 0
        self.explored_count = 0


class RuleValidator:
    """Ověřuje konfiguraci, vytváří přípustné kombinace směn a prohledává podstromy."""

    def __init__(self, config):
        """Předpočítá tabulky dostupnosti, kombinací a horních odhadů kapacity."""
        self.config = config
        self.doctors = list(config.doctors)
        self.num_doctors = len(self.doctors)
        self.days_count = config.days_count if config.days_count > 0 else 0
        self.total_slots = 2 * self.days_count
        self.num_weeks = (self.days_count + 6) // 7 if self.days_count > 0 else 0
        self.max_one_shift_per_day = bool(config.max_one_shift_per_day)
        self.forbid_day_after_night = bool(config.forbid_day_after_night)
        # V režimu UNLIMITED prohledáváme všechny větve, takže řazení není potřeba.
        self.use_smart_ordering = (config.search_mode != MODE_UNLIMITED)

        for doctor in self.doctors:
            doctor.ensure_days(self.days_count)

        self.name_to_index = {}
        for idx, doctor in enumerate(self.doctors):
            trimmed = doctor.name.strip()
            if doctor.name not in self.name_to_index:
                self.name_to_index[doctor.name] = idx
            if trimmed not in self.name_to_index:
                self.name_to_index[trimmed] = idx

        self.min_total = [doc.min_shifts_total for doc in self.doctors]
        self.max_total = [doc.max_shifts_total for doc in self.doctors]
        self.min_week = [doc.min_shifts_per_week for doc in self.doctors]
        self.max_week = [doc.max_shifts_per_week for doc in self.doctors]
        self.min_day_week = [doc.min_day_shifts_per_week for doc in self.doctors]
        self.min_night_week = [doc.min_night_shifts_per_week for doc in self.doctors]
        self.max_consec_days = [doc.max_consecutive_days for doc in self.doctors]
        self.max_consec_nights = [doc.max_consecutive_nights for doc in self.doctors]

        self.has_any_week_day_mins = any(val > 0 for val in self.min_day_week)
        self.has_any_week_mins = any(
            self.min_week[d] > 0 or self.min_day_week[d] > 0 or self.min_night_week[d] > 0
            for d in range(self.num_doctors)
        )
        self.has_any_max_week = any(val is not None for val in self.max_week)
        self.min_total_indices = [d for d in range(self.num_doctors) if self.min_total[d] > 0]
        self.max_total_indices = [d for d in range(self.num_doctors) if self.max_total[d] is not None]
        self.max_week_indices = [d for d in range(self.num_doctors) if self.max_week[d] is not None]
        self.consec_days_indices = [d for d in range(self.num_doctors) if self.max_consec_days[d] is not None]
        self.consec_nights_indices = [d for d in range(self.num_doctors) if self.max_consec_nights[d] is not None]
        self.has_any_consec_limits = bool(self.consec_days_indices or self.consec_nights_indices)
        self.has_any_preferences = False

        self.slot_days = []
        self.slot_is_night = []
        self.slot_weeks = []
        self.slot_required = []
        self.slot_avail_flag = []
        self.slot_combos = []
        self.combo_pref_scores = []
        self.slot_combo_masks = []
        self.slot_combo_prefs = []
        self.slot_all_avail_mask = []

        for slot_idx in range(self.total_slots):
            day = slot_idx // 2
            is_night = (slot_idx % 2 == 1)
            shift_type = SHIFT_NIGHT if is_night else SHIFT_DAY
            self.slot_days.append(day)
            self.slot_is_night.append(is_night)
            self.slot_weeks.append(day // 7)
            self.slot_required.append(self.config.get_required_doctors(day, shift_type))

            flags = []
            for doctor in self.doctors:
                state = doctor.get_slot_state(day, shift_type)
                if state == STATE_UNAVAILABLE:
                    flags.append(0)
                elif state == STATE_PREFERRED:
                    flags.append(2)
                    self.has_any_preferences = True
                else:
                    flags.append(1)
            self.slot_avail_flag.append(flags)

            combos, pref_map = self._build_slot_combinations(slot_idx, day, shift_type, flags)
            self.slot_combos.append(combos)
            self.combo_pref_scores.append(pref_map)

            masks = []
            prefs = []
            all_mask = 0
            for combo in combos:
                m = 0
                for d in combo:
                    m |= (1 << d)
                masks.append(m)
                prefs.append(pref_map.get(combo, 0))
                all_mask |= m
            self.slot_combo_masks.append(masks)
            self.slot_combo_prefs.append(prefs)
            self.slot_all_avail_mask.append(all_mask)

        self._build_capacity_tables()
        self._build_fast_solver_tables()

    def _resolve_doctor_index(self, name):
        """Najde index lékaře podle jména, případně None pokud neexistuje."""
        if name is None:
            return None
        if name in self.name_to_index:
            return self.name_to_index[name]
        trimmed = str(name).strip()
        return self.name_to_index.get(trimmed)

    def _build_slot_combinations(self, slot_idx, day, shift_type, avail_flags):
        """Vygeneruje všechny přípustné seřazené n-tice indexů lékařů pro jeden slot."""
        required = self.slot_required[slot_idx]
        if required < 0 or required > self.num_doctors:
            return ([], {})

        available_docs = []
        for d in range(self.num_doctors):
            if avail_flags[d] > 0:
                available_docs.append(d)

        if len(available_docs) < required:
            return ([], {})

        # Připravíme požadavky na atestace platné pro tento typ směny.
        qual_checks = []
        for req in self.config.qualification_requirements:
            if req.applies_to_shift(shift_type):
                qualified_set = set()
                for d in available_docs:
                    if self.doctors[d].has_qualification(req.qualification):
                        qualified_set.add(d)
                qual_checks.append((req.min_count, qualified_set))

        # Připravíme párová pravidla platná pro daný den v týdnu.
        weekday = self.config.get_weekday(day)
        never_rules = []
        together_rules = []
        for rule in self.config.pair_rules:
            if not rule.applies_on_weekday(weekday):
                continue
            idx_a = self._resolve_doctor_index(rule.doctor_a)
            if idx_a is None:
                continue
            target_set = set()
            for target_name in rule.target_doctors:
                idx_t = self._resolve_doctor_index(target_name)
                if idx_t is not None and idx_t != idx_a:
                    target_set.add(idx_t)
            if not target_set:
                continue
            if rule.rule_type == RULE_NEVER_TOGETHER:
                never_rules.append((idx_a, target_set))
            elif rule.rule_type == RULE_TOGETHER_WITH_ANY:
                together_rules.append((idx_a, target_set))

        valid_combos = []
        pref_map = {}
        for combo in itertools.combinations(available_docs, required):
            combo_set = set(combo)
            is_valid = True

            for min_count, qualified_set in qual_checks:
                matched = 0
                for d in combo:
                    if d in qualified_set:
                        matched += 1
                if matched < min_count:
                    is_valid = False
                    break

            if not is_valid:
                continue

            for idx_a, target_set in never_rules:
                if idx_a in combo_set:
                    for idx_t in target_set:
                        if idx_t in combo_set:
                            is_valid = False
                            break
                if not is_valid:
                    break

            if not is_valid:
                continue

            for idx_a, target_set in together_rules:
                if idx_a in combo_set:
                    found_partner = False
                    for idx_t in target_set:
                        if idx_t in combo_set:
                            found_partner = True
                            break
                    if not found_partner:
                        is_valid = False
                        break

            if is_valid:
                valid_combos.append(combo)
                pref_score = 0
                for d in combo:
                    if avail_flags[d] == 2:
                        pref_score += 1
                pref_map[combo] = pref_score

        return (valid_combos, pref_map)

    def _build_capacity_tables(self):
        """Předpočítá zbývající počty míst a horní odhady dostupnosti pro rychlé ořezávání."""
        self.suffix_seats = [0] * (self.total_slots + 1)
        running_seats = 0
        for slot_idx in range(self.total_slots - 1, -1, -1):
            req = self.slot_required[slot_idx]
            if req > 0:
                running_seats += req
            self.suffix_seats[slot_idx] = running_seats

        self.week_start_day = []
        self.week_end_day = []
        self.week_is_full = []
        for w in range(self.num_weeks):
            w_start = w * 7
            w_end = min((w + 1) * 7, self.days_count) - 1
            self.week_start_day.append(w_start)
            self.week_end_day.append(w_end)
            self.week_is_full.append((w_end - w_start + 1) == 7)

        self.rem_week_day_seats = [0] * self.days_count
        self.rem_week_night_seats = [0] * self.days_count
        for w in range(self.num_weeks):
            day_sum = 0
            night_sum = 0
            for day in range(self.week_end_day[w], self.week_start_day[w] - 1, -1):
                self.rem_week_day_seats[day] = day_sum
                self.rem_week_night_seats[day] = night_sum
                req_d = self.slot_required[2 * day]
                req_n = self.slot_required[2 * day + 1]
                if req_d > 0:
                    day_sum += req_d
                if req_n > 0:
                    night_sum += req_n

        self.day_slot_countable = []
        self.rem_week_day_avail = []
        self.rem_week_night_avail = []
        self.rem_week_max_avail = []
        self.week_total_avail = []
        self.suffix_future_week_cap = []
        self.rem_total_avail_after_day = []

        for d in range(self.num_doctors):
            countable_days = [0] * self.days_count
            rem_day_list = [0] * self.days_count
            rem_night_list = [0] * self.days_count
            rem_max_list = [0] * self.days_count
            week_tot_list = [0] * self.num_weeks

            for w in range(self.num_weeks):
                d_cnt = 0
                n_cnt = 0
                m_cnt = 0
                for day in range(self.week_end_day[w], self.week_start_day[w] - 1, -1):
                    rem_day_list[day] = d_cnt
                    rem_night_list[day] = n_cnt
                    rem_max_list[day] = m_cnt

                    can_day = 1 if (
                        self.slot_avail_flag[2 * day][d] > 0 and self.slot_required[2 * day] > 0
                    ) else 0
                    can_night = 1 if (
                        self.slot_avail_flag[2 * day + 1][d] > 0 and self.slot_required[2 * day + 1] > 0
                    ) else 0
                    countable_days[day] = can_day
                    d_cnt += can_day
                    n_cnt += can_night
                    if self.max_one_shift_per_day:
                        m_cnt += 1 if (can_day or can_night) else 0
                    else:
                        m_cnt += can_day + can_night
                week_tot_list[w] = m_cnt

            suffix_future = [0] * self.num_weeks
            acc_future = 0
            max_w = self.max_week[d]
            for w in range(self.num_weeks - 1, -1, -1):
                suffix_future[w] = acc_future
                cap_u = week_tot_list[w]
                if max_w is not None and max_w < cap_u:
                    cap_u = max_w
                if cap_u < 0:
                    cap_u = 0
                acc_future += cap_u

            rem_total_list = [
                rem_max_list[day] + suffix_future[day // 7]
                for day in range(self.days_count)
            ]

            self.day_slot_countable.append(countable_days)
            self.rem_week_day_avail.append(rem_day_list)
            self.rem_week_night_avail.append(rem_night_list)
            self.rem_week_max_avail.append(rem_max_list)
            self.week_total_avail.append(week_tot_list)
            self.suffix_future_week_cap.append(suffix_future)
            self.rem_total_avail_after_day.append(rem_total_list)

        self.uncapped_rem_avail_sum = [0] * self.days_count
        for day in range(self.days_count):
            total_uncapped = 0
            for d in range(self.num_doctors):
                if self.max_total[d] is None:
                    total_uncapped += self.rem_total_avail_after_day[d][day]
            self.uncapped_rem_avail_sum[day] = total_uncapped

    def _build_fast_solver_tables(self):
        """Předpočítá bitové masky a horní odhady zbývajících směn pro rychlý řešič a memoizaci."""
        self.base_exhausted_total_mask = 0
        for d in self.max_total_indices:
            if self.max_total[d] <= 0:
                self.base_exhausted_total_mask |= (1 << d)

        self.base_exhausted_week_mask = 0
        for d in self.max_week_indices:
            if self.max_week[d] <= 0:
                self.base_exhausted_week_mask |= (1 << d)

        self.always_forbidden_day_mask = 0
        for d in self.consec_days_indices:
            if self.max_consec_days[d] <= 0:
                self.always_forbidden_day_mask |= (1 << d)

        self.always_forbidden_night_mask = self.always_forbidden_day_mask
        for d in self.consec_nights_indices:
            if self.max_consec_nights[d] <= 0:
                self.always_forbidden_night_mask |= (1 << d)

        self.consec_days_mask = 0
        for d in self.consec_days_indices:
            self.consec_days_mask |= (1 << d)

        self.canon_total_docs = tuple(
            d for d in range(self.num_doctors)
            if self.min_total[d] > 0 or self.max_total[d] is not None
        )
        self.canon_full_week_tot_docs = tuple(
            d for d in range(self.num_doctors)
            if self.min_week[d] > 0 or self.max_week[d] is not None
        )
        self.canon_week_day_docs = tuple(d for d in range(self.num_doctors) if self.min_day_week[d] > 0)
        self.canon_week_night_docs = tuple(d for d in range(self.num_doctors) if self.min_night_week[d] > 0)

        self.rem_max_shifts_from_slot = []
        self.rem_max_week_shifts_from_slot = []
        for d in range(self.num_doctors):
            rem_tot = [0] * (self.total_slots + 1)
            rem_wk = [0] * (self.total_slots + 1)
            tot_acc = 0
            wk_acc = 0
            bit_d = 1 << d
            for day in range(self.days_count - 1, -1, -1):
                w = day // 7
                if day == self.week_end_day[w]:
                    wk_acc = 0
                can_night = 1 if (self.slot_all_avail_mask[2 * day + 1] & bit_d) else 0
                can_day = 1 if (self.slot_all_avail_mask[2 * day] & bit_d) else 0
                rem_tot[2 * day + 1] = tot_acc + can_night
                rem_wk[2 * day + 1] = wk_acc + can_night
                if self.max_one_shift_per_day:
                    day_add = 1 if (can_day or can_night) else 0
                else:
                    day_add = can_day + can_night
                tot_acc += day_add
                wk_acc += day_add
                rem_tot[2 * day] = tot_acc
                rem_wk[2 * day] = wk_acc
            self.rem_max_shifts_from_slot.append(rem_tot)
            self.rem_max_week_shifts_from_slot.append(rem_wk)

        self.slot_relevant_trans_mask = []
        for slot_idx in range(self.total_slots):
            if self.slot_is_night[slot_idx]:
                mask = self.consec_days_mask
                if self.max_one_shift_per_day:
                    mask |= self.slot_all_avail_mask[slot_idx]
            else:
                mask = self.slot_all_avail_mask[slot_idx] if self.forbid_day_after_night else 0
            self.slot_relevant_trans_mask.append(mask)

    def has_empty_slot(self):
        """Vrátí True, pokud alespoň jeden slot nemá žádnou přípustnou kombinaci lékařů."""
        for combos in self.slot_combos:
            if len(combos) == 0:
                return True
        return False

    def has_structural_impossibility(self):
        """Rychle zjistí lokální či kapacitní nesplnitelnost zadání ještě před zahájením DFS."""
        if self.num_doctors == 0 or self.days_count <= 0:
            return True
        if self.has_empty_slot():
            return True

        # Kontrola souběhu denní a noční směny v jednom dni (např. pátek v R5X).
        if self.max_one_shift_per_day:
            for day in range(self.days_count):
                day_combos = self.slot_combos[2 * day]
                night_combos = self.slot_combos[2 * day + 1]
                found_disjoint_pair = False
                for c_day in day_combos:
                    day_set = set(c_day)
                    for c_night in night_combos:
                        if day_set.isdisjoint(c_night):
                            found_disjoint_pair = True
                            break
                    if found_disjoint_pair:
                        break
                if not found_disjoint_pair:
                    return True

        # Kontrola přechodu noční směny na následující denní směnu.
        if self.forbid_day_after_night:
            for day in range(self.days_count - 1):
                night_combos = self.slot_combos[2 * day + 1]
                next_day_combos = self.slot_combos[2 * (day + 1)]
                found_transition = False
                for c_night in night_combos:
                    night_set = set(c_night)
                    for c_next in next_day_combos:
                        if night_set.isdisjoint(c_next):
                            found_transition = True
                            break
                    if found_transition:
                        break
                if not found_transition:
                    return True

        # Kontrola celkových limitů a týdenních minim ještě před začátkem období.
        sum_cap = 0
        sum_min = 0
        for d in range(self.num_doctors):
            doc_cap = 0
            for w in range(self.num_weeks):
                avail_w = self.week_total_avail[d][w]
                max_w = self.max_week[d]
                if max_w is not None and max_w < avail_w:
                    doc_cap += max(0, max_w)
                else:
                    doc_cap += avail_w
            max_t = self.max_total[d]
            if max_t is not None and max_t < doc_cap:
                doc_cap = max(0, max_t)
            if doc_cap < self.min_total[d]:
                return True
            sum_cap += doc_cap
            sum_min += self.min_total[d]

        total_seats = self.suffix_seats[0]
        if sum_cap < total_seats or sum_min > total_seats:
            return True

        return False

    def validate_configuration(self):
        """Zkontroluje konfiguraci před výpočtem a vrátí seznam českých varování."""
        warnings = []

        if self.num_doctors == 0:
            warnings.append("Chyba: V konfiguraci není zadán žádný lékař.")
            return warnings

        if self.days_count <= 0:
            warnings.append("Chyba: Počet dnů plánovaného období musí být kladný.")
            return warnings

        # Kontrola duplicitních jmen lékařů.
        seen_names = set()
        for doctor in self.doctors:
            key = doctor.name.strip()
            if key in seen_names:
                warnings.append(
                    "Varování: Duplicitní jméno lékaře '" + key + "' může způsobit nejednoznačnost pravidel."
                )
            seen_names.add(key)

        # Kontrola osobních limitů a dostupnosti jednotlivých lékařů.
        max_possible_period = self.days_count if self.max_one_shift_per_day else 2 * self.days_count
        unrestricted_long_streak = []
        for d, doctor in enumerate(self.doctors):
            name = doctor.name
            if doctor.min_shifts_total < 0:
                warnings.append("Chyba pravidel lékaře " + name + ": min. celkový počet směn nesmí být záporný.")
            if doctor.max_shifts_total is not None and doctor.min_shifts_total > doctor.max_shifts_total:
                warnings.append(
                    "Chyba pravidel lékaře {0}: min. celkem ({1}) je větší než max. celkem ({2}).".format(
                        name, doctor.min_shifts_total, doctor.max_shifts_total
                    )
                )
            if doctor.max_shifts_per_week is not None and doctor.min_shifts_per_week > doctor.max_shifts_per_week:
                warnings.append(
                    "Chyba pravidel lékaře {0}: min. za týden ({1}) je větší než max. za týden ({2}).".format(
                        name, doctor.min_shifts_per_week, doctor.max_shifts_per_week
                    )
                )
            if (
                doctor.max_shifts_per_week is not None
                and (doctor.min_day_shifts_per_week + doctor.min_night_shifts_per_week) > doctor.max_shifts_per_week
            ):
                warnings.append(
                    "Chyba pravidel lékaře {0}: součet min. denních ({1}) a nočních ({2}) směn překračuje max. za týden ({3}).".format(
                        name,
                        doctor.min_day_shifts_per_week,
                        doctor.min_night_shifts_per_week,
                        doctor.max_shifts_per_week,
                    )
                )
            if doctor.min_shifts_total > max_possible_period:
                warnings.append(
                    "Chyba pravidel lékaře {0}: min. celkem ({1}) nelze splnit během {2} dnů.".format(
                        name, doctor.min_shifts_total, self.days_count
                    )
                )
            if doctor.max_consecutive_days is not None and doctor.max_consecutive_days <= 0:
                if doctor.min_shifts_total > 0 or doctor.min_shifts_per_week > 0:
                    warnings.append(
                        "Chyba pravidel lékaře " + name + ": max. po sobě jdoucích dnů <= 0 znemožňuje splnit minima."
                    )
            if doctor.max_consecutive_nights is not None and doctor.max_consecutive_nights <= 0:
                if doctor.min_night_shifts_per_week > 0:
                    warnings.append(
                        "Chyba pravidel lékaře " + name + ": max. po sobě jdoucích nočních <= 0 znemožňuje splnit noční minimum."
                    )

            total_avail_cap = sum(self.week_total_avail[d])
            if total_avail_cap < doctor.min_shifts_total:
                warnings.append(
                    "Nedostatečná dostupnost lékaře {0}: požadováno min. {1} směn, dostupných je jen {2}.".format(
                        name, doctor.min_shifts_total, total_avail_cap
                    )
                )

            for w in range(self.num_weeks):
                if not self.week_is_full[w]:
                    continue
                avail_day_w = 0
                avail_night_w = 0
                for day in range(self.week_start_day[w], self.week_end_day[w] + 1):
                    if self.slot_avail_flag[2 * day][d] > 0 and self.slot_required[2 * day] > 0:
                        avail_day_w += 1
                    if self.slot_avail_flag[2 * day + 1][d] > 0 and self.slot_required[2 * day + 1] > 0:
                        avail_night_w += 1
                avail_tot_w = self.week_total_avail[d][w]

                if avail_day_w < doctor.min_day_shifts_per_week:
                    warnings.append(
                        "Nedostatečná dostupnost lékaře {0} v týdnu {1}: min. denních směn {2}, dostupných jen {3}.".format(
                            name, w + 1, doctor.min_day_shifts_per_week, avail_day_w
                        )
                    )
                if avail_night_w < doctor.min_night_shifts_per_week:
                    warnings.append(
                        "Nedostatečná dostupnost lékaře {0} v týdnu {1}: min. nočních směn {2}, dostupných jen {3}.".format(
                            name, w + 1, doctor.min_night_shifts_per_week, avail_night_w
                        )
                    )
                if avail_tot_w < doctor.min_shifts_per_week:
                    warnings.append(
                        "Nedostatečná dostupnost lékaře {0} v týdnu {1}: min. směn {2}, dostupných jen {3}.".format(
                            name, w + 1, doctor.min_shifts_per_week, avail_tot_w
                        )
                    )

            if self.days_count > 7:
                no_streak_limit = (doctor.max_consecutive_days is None or doctor.max_consecutive_days > 7)
                could_exceed_seven = (doctor.max_shifts_total is None or doctor.max_shifts_total > 7)
                if no_streak_limit and could_exceed_seven:
                    unrestricted_long_streak.append(name)

        # Kontrola personálního pokrytí, souběhu dne/noci a atestací po dnech.
        total_required_seats = 0
        for day in range(self.days_count):
            weekday_name = WEEKDAY_NAMES_CS[self.config.get_weekday(day)]
            req_day = self.slot_required[2 * day]
            req_night = self.slot_required[2 * day + 1]
            total_required_seats += max(0, req_day) + max(0, req_night)

            avail_day = [d for d in range(self.num_doctors) if self.slot_avail_flag[2 * day][d] > 0]
            avail_night = [d for d in range(self.num_doctors) if self.slot_avail_flag[2 * day + 1][d] > 0]

            day_shortage = False
            night_shortage = False

            if req_day > len(avail_day):
                day_shortage = True
                warnings.append(
                    "Nedostatek lékařů: Den {0} ({1}) – denní směna vyžaduje {2}, ale dostupných je jen {3}.".format(
                        day + 1, weekday_name, req_day, len(avail_day)
                    )
                )
            if req_night > len(avail_night):
                night_shortage = True
                warnings.append(
                    "Nedostatek lékařů: Den {0} ({1}) – noční směna vyžaduje {2}, ale dostupných je jen {3}.".format(
                        day + 1, weekday_name, req_night, len(avail_night)
                    )
                )

            union_day = set(avail_day) | set(avail_night)
            if self.max_one_shift_per_day and (req_day + req_night) > len(union_day):
                warnings.append(
                    "Nedostatek personálu: Den {0} ({1}) vyžaduje celkem {2} lékařů ({3} denní + {4} noční) při pravidle max. 1 směna denně, ale dostupných je jen {5}.".format(
                        day + 1, weekday_name, req_day + req_night, req_day, req_night, len(union_day)
                    )
                )

            shift_specs = [
                (2 * day, SHIFT_DAY, req_day, avail_day, "denní", day_shortage),
                (2 * day + 1, SHIFT_NIGHT, req_night, avail_night, "noční", night_shortage),
            ]
            for slot_idx, shift_type, req_cnt, avail_list, shift_label, had_shortage in shift_specs:
                qual_issue = False
                for qreq in self.config.qualification_requirements:
                    if not qreq.applies_to_shift(shift_type):
                        continue
                    if qreq.min_count > req_cnt:
                        qual_issue = True
                        warnings.append(
                            "Neplatný požadavek atestace: Den {0} ({1}) – {2} směna vyžaduje {3}× '{4}', ale velikost směny je jen {5}.".format(
                                day + 1, weekday_name, shift_label, qreq.min_count, qreq.qualification, req_cnt
                            )
                        )
                    else:
                        qual_avail = 0
                        for d in avail_list:
                            if self.doctors[d].has_qualification(qreq.qualification):
                                qual_avail += 1
                        if qual_avail < qreq.min_count:
                            qual_issue = True
                            warnings.append(
                                "Nedostatek atestací: Den {0} ({1}) – {2} směna vyžaduje {3}× '{4}', dostupných s atestací je jen {5}.".format(
                                    day + 1, weekday_name, shift_label, qreq.min_count, qreq.qualification, qual_avail
                                )
                            )
                if not had_shortage and not qual_issue and len(self.slot_combos[slot_idx]) == 0:
                    warnings.append(
                        "Nemožná kombinace: Den {0} ({1}) – {2} směna nemá žádnou přípustnou kombinaci lékařů splňující atestace a párová pravidla.".format(
                            day + 1, weekday_name, shift_label
                        )
                    )

        # Kontrola platnosti jmen v párových pravidlech.
        for rule in self.config.pair_rules:
            if self._resolve_doctor_index(rule.doctor_a) is None:
                warnings.append(
                    "Varování párového pravidla: Lékař '" + rule.doctor_a + "' nebyl v seznamu lékařů nalezen."
                )
            for target_name in rule.target_doctors:
                if self._resolve_doctor_index(target_name) is None:
                    warnings.append(
                        "Varování párového pravidla: Cílový lékař '" + target_name + "' nebyl v seznamu lékařů nalezen."
                    )

        # Kontrola souhrnné kapacity směn a etického limitu 7 po sobě jdoucích dnů.
        if all(doc.max_shifts_total is not None for doc in self.doctors):
            sum_max = sum(doc.max_shifts_total for doc in self.doctors)
            if total_required_seats > sum_max:
                warnings.append(
                    "Nedostatečná celková kapacita: Období vyžaduje {0} směn, ale součet maximálních limitů lékařů je jen {1}.".format(
                        total_required_seats, sum_max
                    )
                )

        sum_min = sum(self.min_total)
        if sum_min > total_required_seats:
            warnings.append(
                "Chyba minimálních úvazků: Součet minimálních směn ({0}) překračuje celkový počet vypsaných směn ({1}).".format(
                    sum_min, total_required_seats
                )
            )

        if unrestricted_long_streak:
            warnings.append(
                "Etické doporučení: Lékaři bez omezení nejvýše 7 pracovních dnů v řadě ({0}) mohou při delším období sloužit přes týden bez přestávky.".format(
                    ", ".join(unrestricted_long_streak)
                )
            )

        return warnings

    def create_initial_state(self):
        """Vytvoří čistý počáteční stav vyhledávání."""
        return SearchState(self.total_slots, self.num_doctors, self.num_weeks)

    def can_place_combo(self, state, slot_idx, combo):
        """Ověří bez mutace stavu, zda lze kombinaci lékařů přiřadit do slotu."""
        day = self.slot_days[slot_idx]
        is_night = self.slot_is_night[slot_idx]
        w = self.slot_weeks[slot_idx]

        last_worked = state.last_worked_day
        consec_days = state.consec_days
        last_night = state.last_night_day
        consec_nights = state.consec_nights
        total_shifts = state.total_shifts
        week_shifts_w = state.week_shifts[w]

        for d in combo:
            if is_night:
                if self.max_one_shift_per_day and last_worked[d] == day:
                    return False
                max_cn = self.max_consec_nights[d]
                if max_cn is not None:
                    n_streak = (consec_nights[d] + 1) if last_night[d] == day - 1 else 1
                    if n_streak > max_cn:
                        return False
                max_cd = self.max_consec_days[d]
                if max_cd is not None and last_worked[d] != day:
                    d_streak = (consec_days[d] + 1) if last_worked[d] == day - 1 else 1
                    if d_streak > max_cd:
                        return False
            else:
                if self.forbid_day_after_night and last_night[d] == day - 1:
                    return False
                max_cd = self.max_consec_days[d]
                if max_cd is not None:
                    d_streak = (consec_days[d] + 1) if last_worked[d] == day - 1 else 1
                    if d_streak > max_cd:
                        return False

            max_t = self.max_total[d]
            if max_t is not None and total_shifts[d] + 1 > max_t:
                return False

            max_w = self.max_week[d]
            if max_w is not None and week_shifts_w[d] + 1 > max_w:
                return False

        return True

    def apply_combo(self, state, slot_idx, combo):
        """Přiřadí kombinaci do slotu a vrátí token předchozích hodnot pro návrat."""
        day = self.slot_days[slot_idx]
        is_night = self.slot_is_night[slot_idx]
        w = self.slot_weeks[slot_idx]

        state.slot_assignments[slot_idx] = combo
        if self.has_any_preferences:
            state.pref_score += self.combo_pref_scores[slot_idx].get(combo, 0)

        saved_prev = []
        for d in combo:
            prev_last_day = state.last_worked_day[d]
            prev_consec_days = state.consec_days[d]
            prev_last_night = state.last_night_day[d]
            prev_consec_nights = state.consec_nights[d]
            saved_prev.append(
                (d, prev_last_day, prev_consec_days, prev_last_night, prev_consec_nights)
            )

            state.total_shifts[d] += 1
            state.week_shifts[w][d] += 1

            if is_night:
                state.week_night_shifts[w][d] += 1
                state.consec_nights[d] = (prev_consec_nights + 1) if prev_last_night == day - 1 else 1
                state.last_night_day[d] = day
                if prev_last_day != day:
                    state.consec_days[d] = (prev_consec_days + 1) if prev_last_day == day - 1 else 1
                    state.last_worked_day[d] = day
            else:
                state.week_day_shifts[w][d] += 1
                state.consec_days[d] = (prev_consec_days + 1) if prev_last_day == day - 1 else 1
                state.last_worked_day[d] = day

        return saved_prev

    def undo_combo(self, state, slot_idx, combo, saved_prev):
        """Vrátí stav zpět před přiřazení kombinace do slot_idx."""
        is_night = self.slot_is_night[slot_idx]
        w = self.slot_weeks[slot_idx]

        state.slot_assignments[slot_idx] = None
        if self.has_any_preferences:
            state.pref_score -= self.combo_pref_scores[slot_idx].get(combo, 0)

        for d, prev_last_day, prev_consec_days, prev_last_night, prev_consec_nights in saved_prev:
            state.total_shifts[d] -= 1
            state.week_shifts[w][d] -= 1
            if is_night:
                state.week_night_shifts[w][d] -= 1
            else:
                state.week_day_shifts[w][d] -= 1
            state.last_worked_day[d] = prev_last_day
            state.consec_days[d] = prev_consec_days
            state.last_night_day[d] = prev_last_night
            state.consec_nights[d] = prev_consec_nights

    def can_finish_from(self, state, slot_idx):
        """Korektní dolní a horní odhady ořezávající prokazatelně nesplnitelné větve."""
        day = self.slot_days[slot_idx]
        is_night = self.slot_is_night[slot_idx]
        w = self.slot_weeks[slot_idx]

        if not is_night:
            if self.week_is_full[w] and self.has_any_week_day_mins:
                rem_day_seats_w = self.rem_week_day_seats[day]
                sum_need_day = 0
                week_day_w = state.week_day_shifts[w]
                for d in range(self.num_doctors):
                    need_day = self.min_day_week[d] - week_day_w[d]
                    if need_day > 0:
                        if need_day > self.rem_week_day_avail[d][day]:
                            return False
                        sum_need_day += need_day
                if sum_need_day > rem_day_seats_w:
                    return False
            return True

        rem_seats_total = self.suffix_seats[slot_idx + 1]
        check_week_mins = self.week_is_full[w] and self.has_any_week_mins

        # Rychlá cesta bez týdenních limitů (např. VT2, VO1): kontrolujeme jen dotčené lékaře.
        if not self.has_any_max_week and not check_week_mins:
            total_shifts = state.total_shifts
            sum_need_total = 0
            for d in self.min_total_indices:
                need = self.min_total[d] - total_shifts[d]
                if need > 0:
                    rem_cap_d = self.rem_total_avail_after_day[d][day]
                    max_t = self.max_total[d]
                    if max_t is not None:
                        rem_t = max_t - total_shifts[d]
                        if rem_t < rem_cap_d:
                            rem_cap_d = rem_t if rem_t > 0 else 0
                    if need > rem_cap_d:
                        return False
                    sum_need_total += need
            if sum_need_total > rem_seats_total:
                return False

            if self.uncapped_rem_avail_sum[day] < rem_seats_total:
                if not self.max_total_indices:
                    return False
                sum_rem_cap = self.uncapped_rem_avail_sum[day]
                for d in self.max_total_indices:
                    rem_t = self.max_total[d] - total_shifts[d]
                    if rem_t > 0:
                        avail_d = self.rem_total_avail_after_day[d][day]
                        sum_rem_cap += rem_t if rem_t < avail_d else avail_d
                if sum_rem_cap < rem_seats_total:
                    return False
            return True

        day_plus_1_in_week = (day + 1 <= self.week_end_day[w])
        sum_rem_cap = 0
        sum_need_total = 0
        sum_need_day_w = 0
        sum_need_night_w = 0
        sum_need_week_w = 0

        week_shifts_w = state.week_shifts[w]
        week_day_w = state.week_day_shifts[w]
        week_night_w = state.week_night_shifts[w]
        total_shifts = state.total_shifts
        last_night_day = state.last_night_day

        for d in range(self.num_doctors):
            rem_avail_w = self.rem_week_max_avail[d][day]
            max_w = self.max_week[d]
            if max_w is not None:
                rem_w_cap = max_w - week_shifts_w[d]
                if rem_w_cap < 0:
                    rem_w_cap = 0
                cap_w = rem_avail_w if rem_avail_w < rem_w_cap else rem_w_cap
            else:
                cap_w = rem_avail_w

            rem_cap_d = cap_w + self.suffix_future_week_cap[d][w]
            max_t = self.max_total[d]
            if max_t is not None:
                rem_t_cap = max_t - total_shifts[d]
                if rem_t_cap < 0:
                    rem_t_cap = 0
                if rem_t_cap < rem_cap_d:
                    rem_cap_d = rem_t_cap
                cap_w_eff = rem_t_cap if rem_t_cap < cap_w else cap_w
            else:
                cap_w_eff = cap_w

            sum_rem_cap += rem_cap_d

            need_total = self.min_total[d] - total_shifts[d]
            if need_total > 0:
                if need_total > rem_cap_d:
                    return False
                sum_need_total += need_total

            if check_week_mins:
                need_day = self.min_day_week[d] - week_day_w[d]
                if need_day > 0:
                    rem_day_d = self.rem_week_day_avail[d][day]
                    if self.forbid_day_after_night and day_plus_1_in_week and last_night_day[d] == day:
                        rem_day_d -= self.day_slot_countable[d][day + 1]
                    if need_day > rem_day_d:
                        return False
                    sum_need_day_w += need_day
                else:
                    need_day = 0

                need_night = self.min_night_week[d] - week_night_w[d]
                if need_night > 0:
                    if need_night > self.rem_week_night_avail[d][day]:
                        return False
                    sum_need_night_w += need_night
                else:
                    need_night = 0

                need_w = self.min_week[d] - week_shifts_w[d]
                if need_w > 0:
                    if need_w > cap_w_eff:
                        return False
                else:
                    need_w = 0

                combined_need_w = need_day + need_night
                if need_w > combined_need_w:
                    combined_need_w = need_w
                sum_need_week_w += combined_need_w

        if sum_rem_cap < rem_seats_total:
            return False
        if sum_need_total > rem_seats_total:
            return False

        if check_week_mins:
            rem_day_seats_w = self.rem_week_day_seats[day]
            rem_night_seats_w = self.rem_week_night_seats[day]
            if sum_need_day_w > rem_day_seats_w:
                return False
            if sum_need_night_w > rem_night_seats_w:
                return False
            if sum_need_week_w > (rem_day_seats_w + rem_night_seats_w):
                return False

        return True

    def is_complete_state_valid(self, state):
        """Ověří finální splnění všech minimálních úvazků na konci období."""
        for d in range(self.num_doctors):
            if state.total_shifts[d] < self.min_total[d]:
                return False
        for w in range(self.num_weeks):
            if not self.week_is_full[w]:
                continue
            for d in range(self.num_doctors):
                if state.week_shifts[w][d] < self.min_week[d]:
                    return False
                if state.week_day_shifts[w][d] < self.min_day_week[d]:
                    return False
                if state.week_night_shifts[w][d] < self.min_night_week[d]:
                    return False
        return True

    def _score_combo(self, state, slot_idx, combo):
        """Heuristicky ohodnotí kombinaci pro rychlé nalezení prvního validního rozpisu."""
        day = self.slot_days[slot_idx]
        is_night = self.slot_is_night[slot_idx]
        w = self.slot_weeks[slot_idx]
        is_full_week = self.week_is_full[w]

        avail_flags = self.slot_avail_flag[slot_idx]
        total_shifts = state.total_shifts
        week_shifts_w = state.week_shifts[w]
        week_day_w = state.week_day_shifts[w]
        week_night_w = state.week_night_shifts[w]
        last_worked = state.last_worked_day
        consec_days = state.consec_days

        score = 0
        for d in combo:
            # Nejvyšší prioritu mají dosud nesplněná týdenní a celková minima.
            if is_full_week:
                if not is_night and week_day_w[d] < self.min_day_week[d]:
                    score += 1000
                if is_night and week_night_w[d] < self.min_night_week[d]:
                    score += 1000
                if week_shifts_w[d] < self.min_week[d]:
                    score += 400

            if total_shifts[d] < self.min_total[d]:
                score += 200

            if avail_flags[d] == 2:
                score += 150

            # Vyvažujeme zátěž a šetříme lékaře s těsným horním limitem směn či řady.
            score -= total_shifts[d] * 10
            score -= week_shifts_w[d] * 5

            max_t = self.max_total[d]
            if max_t is not None:
                slack = max_t - total_shifts[d]
                if slack <= 4:
                    score -= 40
                else:
                    score -= 20

            max_cd = self.max_consec_days[d]
            if max_cd is not None and last_worked[d] == day - 1:
                score -= (consec_days[d] + 1) * 20

        return score

    def get_candidate_combos(self, state, slot_idx):
        """Vrátí přípustné kombinace pro slot, seřazené heuristikou v režimech LIMIT/TIMEOUT."""
        combos = self.slot_combos[slot_idx]
        if not self.use_smart_ordering or len(combos) <= 1:
            return combos
        scored = []
        for combo in combos:
            if self.can_place_combo(state, slot_idx, combo):
                scored.append((self._score_combo(state, slot_idx, combo), combo))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        ordered = []
        for _, combo in scored:
            ordered.append(combo)
        return ordered

    def build_schedule_result(self, slot_assignments, preference_score=None):
        """Převede sekvenci přiřazených indexů lékařů na objekt ScheduleResult."""
        assignments = []
        doctor_counts = {}
        for doctor in self.doctors:
            doctor_counts[doctor.name] = {
                SHIFT_DAY: 0,
                SHIFT_NIGHT: 0,
                "TOTAL": 0,
            }

        computed_pref = 0
        for day in range(self.days_count):
            day_tuple = slot_assignments[2 * day] or ()
            night_tuple = slot_assignments[2 * day + 1] or ()

            day_names = []
            for d in day_tuple:
                name = self.doctors[d].name
                day_names.append(name)
                doctor_counts[name][SHIFT_DAY] += 1
                doctor_counts[name]["TOTAL"] += 1
                if preference_score is None and self.slot_avail_flag[2 * day][d] == 2:
                    computed_pref += 1

            night_names = []
            for d in night_tuple:
                name = self.doctors[d].name
                night_names.append(name)
                doctor_counts[name][SHIFT_NIGHT] += 1
                doctor_counts[name]["TOTAL"] += 1
                if preference_score is None and self.slot_avail_flag[2 * day + 1][d] == 2:
                    computed_pref += 1

            assignments.append({
                SHIFT_DAY: day_names,
                SHIFT_NIGHT: night_names,
            })

        final_pref = preference_score if preference_score is not None else computed_pref
        return ScheduleResult(
            assignments=assignments,
            preference_score=final_pref,
            doctor_counts=doctor_counts,
        )

    def _build_canon_key(self, state, slot_idx, day, is_night, w, worked_today_mask, prev_night_mask):
        """Vytvoří kanonický klíč stavu zaručující totožnou množinu validních dokončení."""
        total_shifts = state.total_shifts
        min_total = self.min_total
        max_total = self.max_total
        rem_max_tot = self.rem_max_shifts_from_slot

        if self.canon_total_docs:
            tot_parts = []
            for d in self.canon_total_docs:
                ts = total_shifts[d]
                mt = min_total[d]
                mx = max_total[d]
                if mx is None:
                    tot_parts.append(ts if ts < mt else mt)
                elif ts >= mt and (mx - ts) >= rem_max_tot[d][slot_idx]:
                    tot_parts.append(-1)
                else:
                    tot_parts.append(ts)
            tot_key = tuple(tot_parts)
        else:
            tot_key = None

        if self.has_any_max_week or (self.week_is_full[w] and self.has_any_week_mins):
            week_shifts_w = state.week_shifts[w]
            min_week = self.min_week
            max_week = self.max_week
            rem_max_wk = self.rem_max_week_shifts_from_slot
            is_full_w = self.week_is_full[w]

            if is_full_w:
                wt_parts = []
                for d in self.canon_full_week_tot_docs:
                    ws = week_shifts_w[d]
                    mw = min_week[d]
                    mxw = max_week[d]
                    if mxw is None:
                        wt_parts.append(ws if ws < mw else mw)
                    elif ws >= mw and (mxw - ws) >= rem_max_wk[d][slot_idx]:
                        wt_parts.append(-1)
                    else:
                        wt_parts.append(ws)
                wt_key = tuple(wt_parts) if wt_parts else None

                if self.canon_week_day_docs:
                    week_day_w = state.week_day_shifts[w]
                    min_dw = self.min_day_week
                    wd_key = tuple(
                        week_day_w[d] if week_day_w[d] < min_dw[d] else min_dw[d]
                        for d in self.canon_week_day_docs
                    )
                else:
                    wd_key = None

                if self.canon_week_night_docs:
                    week_night_w = state.week_night_shifts[w]
                    min_nw = self.min_night_week
                    wn_key = tuple(
                        week_night_w[d] if week_night_w[d] < min_nw[d] else min_nw[d]
                        for d in self.canon_week_night_docs
                    )
                else:
                    wn_key = None

                wk_key = (wt_key, wd_key, wn_key)
            else:
                wt_parts = []
                for d in self.max_week_indices:
                    ws = week_shifts_w[d]
                    mxw = max_week[d]
                    if (mxw - ws) >= rem_max_wk[d][slot_idx]:
                        wt_parts.append(-1)
                    else:
                        wt_parts.append(ws)
                wk_key = tuple(wt_parts) if wt_parts else None
        else:
            wk_key = None

        rel_mask = self.slot_relevant_trans_mask[slot_idx]
        if is_night:
            trans_bits = worked_today_mask & rel_mask
        else:
            trans_bits = prev_night_mask & rel_mask

        if self.has_any_consec_limits:
            last_worked = state.last_worked_day
            consec_days = state.consec_days
            last_night = state.last_night_day
            consec_nights = state.consec_nights
            if is_night:
                cd_key = tuple(
                    consec_days[d] if last_worked[d] >= day - 1 else 0
                    for d in self.consec_days_indices
                ) if self.consec_days_indices else None
            else:
                cd_key = tuple(
                    consec_days[d] if last_worked[d] == day - 1 else 0
                    for d in self.consec_days_indices
                ) if self.consec_days_indices else None
            cn_key = tuple(
                consec_nights[d] if last_night[d] == day - 1 else 0
                for d in self.consec_nights_indices
            ) if self.consec_nights_indices else None
            return (slot_idx, trans_bits, tot_key, wk_key, cd_key, cn_key)

        return (slot_idx, trans_bits, tot_key, wk_key)

    def _count_last_slot_directly(
        self,
        state,
        slot_idx,
        day,
        is_night,
        w,
        forbidden_mask,
    ):
        """Spočítá validní obsazení posledního slotu přímo bez rekurze a alokací."""
        total_shifts = state.total_shifts
        must_mask = 0

        for d in self.min_total_indices:
            need = self.min_total[d] - total_shifts[d]
            if need > 0:
                if need > 1:
                    return 0
                must_mask |= (1 << d)

        if self.week_is_full[w] and self.has_any_week_mins:
            week_shifts_w = state.week_shifts[w]
            for d in self.canon_full_week_tot_docs:
                need_w = self.min_week[d] - week_shifts_w[d]
                if need_w > 0:
                    if need_w > 1:
                        return 0
                    must_mask |= (1 << d)

            if is_night:
                week_night_w = state.week_night_shifts[w]
                for d in self.canon_week_night_docs:
                    need_n = self.min_night_week[d] - week_night_w[d]
                    if need_n > 0:
                        if need_n > 1:
                            return 0
                        must_mask |= (1 << d)
            else:
                week_day_w = state.week_day_shifts[w]
                for d in self.canon_week_day_docs:
                    need_d = self.min_day_week[d] - week_day_w[d]
                    if need_d > 0:
                        if need_d > 1:
                            return 0
                        must_mask |= (1 << d)

        if must_mask & forbidden_mask:
            return 0

        req = self.slot_required[slot_idx]
        if must_mask.bit_count() > req:
            return 0

        if req == 1:
            valid_mask = self.slot_all_avail_mask[slot_idx] & ~forbidden_mask
            if must_mask:
                return 1 if (valid_mask & must_mask) else 0
            return valid_mask.bit_count()

        cnt = 0
        for cm in self.slot_combo_masks[slot_idx]:
            if not (cm & forbidden_mask) and (cm & must_mask) == must_mask:
                cnt += 1
        return cnt

    def solve_from_prefix(
        self,
        prefix_slots,
        next_slot,
        on_solution,
        on_node_visited=None,
        on_batch_found=None,
        is_counting_only=None,
        memo=None,
    ):
        """Spustí optimalizované DFS s bitovými maskami a memoizací podstromů."""
        if self.has_structural_impossibility():
            return 0

        if self.total_slots + 100 > sys.getrecursionlimit():
            sys.setrecursionlimit(self.total_slots + 200)

        state = self.create_initial_state()
        for slot_idx in range(next_slot):
            combo = prefix_slots[slot_idx]
            if not self.can_place_combo(state, slot_idx, combo):
                return state.explored_count
            self.apply_combo(state, slot_idx, combo)
            if not self.can_finish_from(state, slot_idx):
                return state.explored_count

        if next_slot == self.total_slots:
            state.explored_count += 1
            if on_node_visited is not None:
                on_node_visited(state.explored_count)
            if self.is_complete_state_valid(state):
                on_solution(state)
            return state.explored_count

        start_day = self.slot_days[next_slot]
        start_week = self.slot_weeks[next_slot]

        exhausted_total_mask = self.base_exhausted_total_mask
        for d in self.max_total_indices:
            if state.total_shifts[d] >= self.max_total[d]:
                exhausted_total_mask |= (1 << d)

        exhausted_week_mask = self.base_exhausted_week_mask
        week_shifts_start = state.week_shifts[start_week]
        for d in self.max_week_indices:
            if week_shifts_start[d] >= self.max_week[d]:
                exhausted_week_mask |= (1 << d)

        worked_today_mask = 0
        if self.slot_is_night[next_slot]:
            for d in range(self.num_doctors):
                if state.last_worked_day[d] == start_day:
                    worked_today_mask |= (1 << d)

        prev_night_mask = 0
        for d in range(self.num_doctors):
            if state.last_night_day[d] == start_day - 1:
                prev_night_mask |= (1 << d)

        if memo is None:
            memo = {}
        max_memo_entries = 250000

        last_slot_idx = self.total_slots - 1
        slot_days = self.slot_days
        slot_is_night = self.slot_is_night
        slot_weeks = self.slot_weeks
        slot_combos = self.slot_combos
        slot_combo_masks = self.slot_combo_masks
        slot_combo_prefs = self.slot_combo_prefs

        last_worked = state.last_worked_day
        consec_days = state.consec_days
        last_night = state.last_night_day
        consec_nights = state.consec_nights
        total_shifts = state.total_shifts
        week_shifts = state.week_shifts
        week_day_shifts = state.week_day_shifts
        week_night_shifts = state.week_night_shifts
        slot_assignments = state.slot_assignments

        max_one = self.max_one_shift_per_day
        forbid_dan = self.forbid_day_after_night
        max_total = self.max_total
        max_week = self.max_week
        max_cd_arr = self.max_consec_days
        max_cn_arr = self.max_consec_nights
        consec_days_indices = self.consec_days_indices
        consec_nights_indices = self.consec_nights_indices
        always_forbid_day = self.always_forbidden_day_mask
        always_forbid_night = self.always_forbidden_night_mask
        base_exh_week = self.base_exhausted_week_mask
        use_smart = self.use_smart_ordering
        has_prefs = self.has_any_preferences
        has_consec = self.has_any_consec_limits

        def dfs(slot_idx, wt_mask, pn_mask, exh_tot_mask, exh_wk_mask):
            state.explored_count += 1
            if on_node_visited is not None and (state.explored_count == 1 or (state.explored_count & 4095) == 0):
                if not on_node_visited(state.explored_count):
                    return (False, 0)

            counting = bool(is_counting_only()) if is_counting_only is not None else False
            canon_key = self._build_canon_key(state, slot_idx, slot_days[slot_idx], slot_is_night[slot_idx], slot_weeks[slot_idx], wt_mask, pn_mask)
            cached = memo.get(canon_key)
            if cached == 0:
                return (True, 0)
            if cached is not None and counting:
                if on_batch_found is not None:
                    if not on_batch_found(cached):
                        return (False, cached)
                return (True, cached)

            day = slot_days[slot_idx]
            is_night = slot_is_night[slot_idx]
            w = slot_weeks[slot_idx]

            if is_night:
                forb_mask = exh_tot_mask | exh_wk_mask | always_forbid_night
                if max_one:
                    forb_mask |= wt_mask
                if has_consec:
                    for d in consec_days_indices:
                        if last_worked[d] == day - 1 and consec_days[d] >= max_cd_arr[d]:
                            forb_mask |= (1 << d)
                    for d in consec_nights_indices:
                        if last_night[d] == day - 1 and consec_nights[d] >= max_cn_arr[d]:
                            forb_mask |= (1 << d)
            else:
                forb_mask = exh_tot_mask | exh_wk_mask | always_forbid_day
                if forbid_dan:
                    forb_mask |= pn_mask
                if has_consec:
                    for d in consec_days_indices:
                        if last_worked[d] == day - 1 and consec_days[d] >= max_cd_arr[d]:
                            forb_mask |= (1 << d)

            if counting and slot_idx == last_slot_idx:
                cnt = self._count_last_slot_directly(state, slot_idx, day, is_night, w, forb_mask)
                if len(memo) < max_memo_entries:
                    memo[canon_key] = cnt
                if cnt > 0 and on_batch_found is not None:
                    if not on_batch_found(cnt):
                        return (False, cnt)
                return (True, cnt)

            combos = slot_combos[slot_idx]
            masks = slot_combo_masks[slot_idx]
            prefs = slot_combo_prefs[slot_idx]

            if use_smart and not counting:
                scored_indices = []
                for idx, cm in enumerate(masks):
                    if not (cm & forb_mask):
                        scored_indices.append((self._score_combo(state, slot_idx, combos[idx]), idx))
                scored_indices.sort(key=lambda pair: pair[0], reverse=True)
                iter_indices = [pair[1] for pair in scored_indices]
            else:
                iter_indices = None

            week_shifts_w = week_shifts[w]
            shift_type_arr = week_night_shifts[w] if is_night else week_day_shifts[w]
            is_last_slot = (slot_idx == last_slot_idx)
            next_slot_idx = slot_idx + 1
            next_is_same_week = (not is_last_slot) and (slot_weeks[next_slot_idx] == w)

            subtree_total = 0
            keep_going = True

            # Rychlá větev pro směny s jedním lékařem bez zbytečných alokací.
            if iter_indices is None and len(combos) > 0 and len(combos[0]) == 1:
                for idx, cm in enumerate(masks):
                    if cm & forb_mask:
                        continue
                    combo = combos[idx]
                    d = combo[0]
                    prev_ld = last_worked[d]
                    prev_cd = consec_days[d]
                    prev_ln = last_night[d]
                    prev_cn = consec_nights[d]

                    slot_assignments[slot_idx] = combo
                    new_ts = total_shifts[d] + 1
                    total_shifts[d] = new_ts
                    new_ws = week_shifts_w[d] + 1
                    week_shifts_w[d] = new_ws
                    shift_type_arr[d] += 1
                    if has_prefs:
                        state.pref_score += prefs[idx]

                    new_exh_tot = exh_tot_mask | cm if (max_total[d] is not None and new_ts >= max_total[d]) else exh_tot_mask
                    new_exh_wk = exh_wk_mask | cm if (max_week[d] is not None and new_ws >= max_week[d]) else exh_wk_mask

                    if is_night:
                        consec_nights[d] = (prev_cn + 1) if prev_ln == day - 1 else 1
                        last_night[d] = day
                        if prev_ld != day:
                            consec_days[d] = (prev_cd + 1) if prev_ld == day - 1 else 1
                            last_worked[d] = day
                    else:
                        consec_days[d] = (prev_cd + 1) if prev_ld == day - 1 else 1
                        last_worked[d] = day

                    if self.can_finish_from(state, slot_idx):
                        if is_last_slot:
                            keep_going = bool(on_solution(state))
                            subtree_total += 1
                        else:
                            if is_night:
                                next_wt = 0
                                next_pn = cm
                                next_ew = new_exh_wk if next_is_same_week else base_exh_week
                            else:
                                next_wt = wt_mask | cm
                                next_pn = pn_mask
                                next_ew = new_exh_wk
                            keep_going, child_cnt = dfs(next_slot_idx, next_wt, next_pn, new_exh_tot, next_ew)
                            subtree_total += child_cnt

                    slot_assignments[slot_idx] = None
                    total_shifts[d] = new_ts - 1
                    week_shifts_w[d] = new_ws - 1
                    shift_type_arr[d] -= 1
                    if has_prefs:
                        state.pref_score -= prefs[idx]
                    last_worked[d] = prev_ld
                    consec_days[d] = prev_cd
                    last_night[d] = prev_ln
                    consec_nights[d] = prev_cn

                    if not keep_going:
                        break
            else:
                if iter_indices is not None:
                    indices_iterable = iter_indices
                else:
                    indices_iterable = range(len(masks))

                for idx in indices_iterable:
                    cm = masks[idx]
                    if iter_indices is None and (cm & forb_mask):
                        continue
                    combo = combos[idx]

                    slot_assignments[slot_idx] = combo
                    if has_prefs:
                        state.pref_score += prefs[idx]

                    saved_prev = []
                    new_exh_tot = exh_tot_mask
                    new_exh_wk = exh_wk_mask
                    for d in combo:
                        prev_ld = last_worked[d]
                        prev_cd = consec_days[d]
                        prev_ln = last_night[d]
                        prev_cn = consec_nights[d]
                        saved_prev.append((d, prev_ld, prev_cd, prev_ln, prev_cn))

                        new_ts = total_shifts[d] + 1
                        total_shifts[d] = new_ts
                        new_ws = week_shifts_w[d] + 1
                        week_shifts_w[d] = new_ws
                        shift_type_arr[d] += 1

                        if max_total[d] is not None and new_ts >= max_total[d]:
                            new_exh_tot |= (1 << d)
                        if max_week[d] is not None and new_ws >= max_week[d]:
                            new_exh_wk |= (1 << d)

                        if is_night:
                            consec_nights[d] = (prev_cn + 1) if prev_ln == day - 1 else 1
                            last_night[d] = day
                            if prev_ld != day:
                                consec_days[d] = (prev_cd + 1) if prev_ld == day - 1 else 1
                                last_worked[d] = day
                        else:
                            consec_days[d] = (prev_cd + 1) if prev_ld == day - 1 else 1
                            last_worked[d] = day

                    if self.can_finish_from(state, slot_idx):
                        if is_last_slot:
                            keep_going = bool(on_solution(state))
                            subtree_total += 1
                        else:
                            if is_night:
                                next_wt = 0
                                next_pn = cm
                                next_ew = new_exh_wk if next_is_same_week else base_exh_week
                            else:
                                next_wt = wt_mask | cm
                                next_pn = pn_mask
                                next_ew = new_exh_wk
                            keep_going, child_cnt = dfs(next_slot_idx, next_wt, next_pn, new_exh_tot, next_ew)
                            subtree_total += child_cnt

                    slot_assignments[slot_idx] = None
                    if has_prefs:
                        state.pref_score -= prefs[idx]
                    for d, prev_ld, prev_cd, prev_ln, prev_cn in saved_prev:
                        total_shifts[d] -= 1
                        week_shifts_w[d] -= 1
                        shift_type_arr[d] -= 1
                        last_worked[d] = prev_ld
                        consec_days[d] = prev_cd
                        last_night[d] = prev_ln
                        consec_nights[d] = prev_cn

                    if not keep_going:
                        break

            if keep_going and len(memo) < max_memo_entries:
                memo[canon_key] = subtree_total
            return (keep_going, subtree_total)

        dfs(next_slot, worked_today_mask, prev_night_mask, exhausted_total_mask, exhausted_week_mask)
        return state.explored_count

    def solve_single_process(self, max_stored_results=200):
        """Jednovláknově vyřeší konfiguraci a vrátí (celkem_nalezeno, vzorky_rozpisů)."""
        if self.has_structural_impossibility():
            return (0, [])

        is_limit = (self.config.search_mode == MODE_LIMIT)
        solution_limit = self.config.solution_limit
        if is_limit and solution_limit <= 0:
            return (0, [])

        if is_limit:
            max_to_store = min(solution_limit, 1000)
        else:
            max_to_store = max(0, int(max_stored_results))

        found_holder = [0]
        stored_results = []
        counting_only_holder = [False]

        def on_solution(state):
            if is_limit and found_holder[0] >= solution_limit:
                return False
            found_holder[0] += 1
            if len(stored_results) < max_to_store:
                stored_results.append(
                    self.build_schedule_result(state.slot_assignments, state.pref_score)
                )
            if not is_limit and len(stored_results) >= max_to_store:
                counting_only_holder[0] = True
            if is_limit and found_holder[0] >= solution_limit:
                return False
            return True

        def on_batch_found(batch_cnt):
            found_holder[0] += batch_cnt
            return True

        def is_counting_only():
            return counting_only_holder[0]

        if not is_limit and max_to_store == 0:
            counting_only_holder[0] = True

        self.solve_from_prefix(
            (),
            0,
            on_solution,
            on_batch_found=on_batch_found,
            is_counting_only=is_counting_only,
        )
        return (found_holder[0], stored_results)
