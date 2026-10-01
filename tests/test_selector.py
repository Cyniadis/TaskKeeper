from datetime import date, timedelta

from app.domain.frequency import Frequency, Period
from app.domain.priority import effective_priority, lateness_days, score
from app.domain.selector import is_eligible, select_daily
from app.domain.settings import PlanSettings, PriorityMode
from app.domain.task import Task, TaskKind

# Samedi 28 novembre 2026 (weekday() == 5)
TODAY = date(2026, 11, 28)
LONG_AGO = TODAY - timedelta(days=400)


def chore(name="t", freq="1xjour", duration=10, prio=5.0, done=None, created=TODAY, **kw) -> Task:
    return Task(name=name, frequency=freq, duration=duration, initial_priority=prio,
                done_date=done, created_date=created, **kw)


def onetime(name="o", duration=10, due=None, **kw) -> Task:
    return Task(name=name, kind=TaskKind.ONETIME, duration=duration, due_override=due,
                created_date=LONG_AGO, **kw)


def names(selection):
    return [t.name for t in selection.selected]


# -- fréquence -------------------------------------------------------------

def test_frequency_parse():
    assert Frequency.parse("2xsemaine") == Frequency(2, Period.WEEK)
    assert Frequency.parse("1xan").interval_days == 365
    assert Frequency.parse("3xsemaine").interval_days == 2
    assert Frequency.parse("n'importe quoi") == Frequency()
    assert Frequency.parse("0xjour") == Frequency()
    assert Frequency.parse(None) == Frequency()


# -- échéance -----------------------------------------------------------------

def test_never_done_is_due_from_creation():
    t = chore(created=TODAY)
    assert t.due_date() == TODAY


def test_due_is_last_done_plus_interval():
    t = chore(freq="1xsemaine", done=TODAY - timedelta(days=3))
    assert t.due_date() == TODAY + timedelta(days=4)


def test_weekly_not_eligible_before_interval_but_eligible_after():
    # L'ancien code avait cette condition inversée.
    s = PlanSettings()
    early = chore(freq="1xsemaine", done=TODAY - timedelta(days=3))
    on_time = chore(freq="1xsemaine", done=TODAY - timedelta(days=7))
    assert not is_eligible(early, TODAY, {}, s)
    assert is_eligible(on_time, TODAY, {}, s)


def test_done_today_is_not_selected_again():
    t = chore(done=TODAY)
    assert select_daily([t], TODAY, PlanSettings()).selected == []


# -- priorité ----------------------------------------------------------------

def test_linear_priority_example():
    t = chore(freq="1xjour", prio=5, done=TODAY - timedelta(days=4))  # due il y a 3 jours
    assert lateness_days(t, TODAY) == 3
    assert effective_priority(t, TODAY, PlanSettings()) == 6.5


def test_proportional_priority_depends_on_interval():
    s = PlanSettings(priority_mode=PriorityMode.PROPORTIONAL)
    daily = chore(freq="1xjour", prio=5, done=TODAY - timedelta(days=4))
    weekly = chore(freq="1xsemaine", prio=5, done=TODAY - timedelta(days=10))
    yearly = chore(freq="1xan", prio=5, done=TODAY - timedelta(days=368))
    assert effective_priority(daily, TODAY, s) == 20
    assert round(effective_priority(weekly, TODAY, s), 2) == 7.14
    assert round(effective_priority(yearly, TODAY, s), 2) == 5.04


def test_proportional_priority_is_capped():
    s = PlanSettings(priority_mode=PriorityMode.PROPORTIONAL)
    very_late = chore(freq="1xjour", prio=5, done=TODAY - timedelta(days=100))
    assert effective_priority(very_late, TODAY, s) == 5 + 3 * 5


def test_not_late_means_initial_priority():
    t = chore(prio=7, done=TODAY - timedelta(days=1))
    assert effective_priority(t, TODAY, PlanSettings()) == 7


# -- jour préféré --------------------------------------------------------------

def test_preferred_weekday_adds_bonus():
    s = PlanSettings()
    saturday = chore(preferred_weekday=5)
    friday = chore(preferred_weekday=4)
    assert score(saturday, TODAY, s) == score(friday, TODAY, s) + s.weekday_bonus


def test_preferred_weekday_allows_advancing_up_to_two_days():
    s = PlanSettings()
    due_in_2 = chore(freq="1xsemaine", done=TODAY - timedelta(days=5), preferred_weekday=5)
    due_in_3 = chore(freq="1xsemaine", done=TODAY - timedelta(days=4), preferred_weekday=5)
    other_day = chore(freq="1xsemaine", done=TODAY - timedelta(days=5), preferred_weekday=2)
    no_pref = chore(freq="1xsemaine", done=TODAY - timedelta(days=5))
    assert is_eligible(due_in_2, TODAY, {}, s)
    assert not is_eligible(due_in_3, TODAY, {}, s)
    assert not is_eligible(other_day, TODAY, {}, s)
    assert not is_eligible(no_pref, TODAY, {}, s)


# -- budget -------------------------------------------------------------------

def test_maximises_priority_within_window():
    s = PlanSettings(daily_budget=60)
    a = chore("A", duration=30, prio=10)
    b = chore("B", duration=30, prio=9)
    c = chore("C", duration=30, prio=1)
    assert sorted(names(select_daily([a, b, c], TODAY, s))) == ["A", "B"]


def test_flexibility_allows_exceeding_budget():
    s = PlanSettings(daily_budget=60, flexibility=0.2)  # fenêtre 48..72
    a = chore("A", duration=35)
    b = chore("B", duration=35)
    sel = select_daily([a, b], TODAY, s)
    assert sel.total_minutes == 70


def test_never_exceeds_upper_bound():
    s = PlanSettings(daily_budget=60, flexibility=0.2)
    sel = select_daily([chore(str(i), duration=25) for i in range(5)], TODAY, s)
    assert sel.total_minutes <= 72


def test_priority_beats_filling_the_budget():
    # L'ancien knapsack maximisait le temps rempli ; ici la priorité prime.
    s = PlanSettings(daily_budget=60, flexibility=0.2)  # fenêtre 48..72
    important = chore("important", duration=20, prio=15, created=TODAY)
    fillers = [chore(f"f{i}", duration=30, prio=1, created=TODAY) for i in range(2)]
    sel = select_daily([important] + fillers, TODAY, s)
    # Les deux fillers remplissent exactement 60 min, mais important + un filler
    # (50 min) vaut bien plus en priorité.
    assert "important" in names(sel)
    assert sel.total_minutes == 50


def test_tie_prefers_total_closest_to_budget():
    s = PlanSettings(daily_budget=60, flexibility=0.2)
    # Deux combinaisons de même score total : 50 min ou 70 min -> 50 et 70 sont à 10 du budget,
    # on ajoute une option à 55 min de même score pour vérifier la proximité.
    a = chore("A", duration=55, prio=5)
    b = chore("B", duration=70, prio=5)
    assert names(select_daily([a, b], TODAY, s)) == ["A"]


def test_takes_everything_when_below_budget():
    s = PlanSettings(daily_budget=120)
    tasks = [chore(str(i), duration=10) for i in range(3)]
    assert select_daily(tasks, TODAY, s).total_minutes == 30


# -- imposées et ponctuelles -------------------------------------------------------

def test_manual_reschedule_is_always_included_even_over_budget():
    s = PlanSettings(daily_budget=30)
    big = chore("big", freq="1xan", duration=120, done=TODAY - timedelta(days=10))
    big.reschedule(TODAY)
    other = chore("other", duration=10)
    sel = select_daily([big, other], TODAY, s)
    assert names(sel) == ["big"]
    assert "big" in {t.name for t in sel.selected if t.id in sel.mandatory_ids}


def test_future_reschedule_is_not_selected_yet():
    t = chore()
    t.reschedule(TODAY + timedelta(days=2))
    assert select_daily([t], TODAY, PlanSettings()).selected == []


def test_onetime_without_due_never_auto_selected():
    assert select_daily([onetime()], TODAY, PlanSettings()).selected == []


def test_onetime_with_due_is_included_and_counts_in_budget():
    s = PlanSettings(daily_budget=60)
    o = onetime("rdv", duration=40, due=TODAY)
    recurring = [chore(str(i), duration=15) for i in range(3)]
    sel = select_daily([o] + recurring, TODAY, s)
    assert sel.selected[0].name == "rdv"
    assert 48 <= sel.total_minutes <= 72


def test_finished_onetime_is_ignored():
    o = onetime(due=TODAY - timedelta(days=1))
    o.complete(TODAY - timedelta(days=1))
    assert select_daily([o], TODAY, PlanSettings()).selected == []


def test_skip_pushes_next_due_by_one_interval():
    t = chore(freq="1xsemaine")
    t.skip(TODAY)
    assert t.due_date() == TODAY + timedelta(days=7)
    assert select_daily([t], TODAY, PlanSettings()).selected == []


# -- prérequis ----------------------------------------------------------------

def test_prereq_blocks_until_done_within_window():
    s = PlanSettings()
    wash = chore("lessive")
    putaway = chore("ranger", prereq_id=wash.id, prereq_window_days=1)
    assert "ranger" not in names(select_daily([wash, putaway], TODAY, s))

    wash.complete(TODAY)
    assert "ranger" in names(select_daily([wash, putaway], TODAY, s))

    wash.complete(TODAY - timedelta(days=3))
    assert "ranger" not in names(select_daily([wash, putaway], TODAY, s))


def test_mandatory_bypasses_prereq():
    wash = chore("lessive")
    putaway = chore("ranger", prereq_id=wash.id)
    putaway.reschedule(TODAY)
    assert "ranger" in names(select_daily([wash, putaway], TODAY, PlanSettings()))


# -- seuil d'imposition (retard excessif) ---------------------------------------

def late_by(days: int, **kw) -> Task:
    """Tâche récurrente dont l'échéance est dépassée de `days` jours."""
    freq = kw.get("freq", "1xjour")
    interval = Frequency.parse(freq).interval_days
    return chore(done=TODAY - timedelta(days=interval + days), **kw)


def test_overdue_threshold_depends_on_frequency():
    s = PlanSettings()
    assert s.overdue_threshold_days(1) == 2        # quotidienne : plancher de 2 jours
    assert s.overdue_threshold_days(7) == 3.5      # hebdomadaire : demi-intervalle
    assert s.overdue_threshold_days(30.4) == 15.2  # mensuelle
    assert s.overdue_threshold_days(365) == 30     # annuelle : plafonnée


def test_big_rare_task_is_forced_once_late_enough_even_if_budget_is_full():
    s = PlanSettings(daily_budget=60)
    fillers = [chore(f"f{i}", duration=5, prio=8) for i in range(13)]  # 65 min
    big = late_by(16, name="vitres", freq="1xmois", duration=45, prio=2)
    sel = select_daily(fillers + [big], TODAY, s)
    assert "vitres" in names(sel)
    assert big.id in sel.overdue_ids


def test_big_task_not_forced_before_threshold():
    s = PlanSettings(daily_budget=60)
    fillers = [chore(f"f{i}", duration=5, prio=8) for i in range(13)]
    big = late_by(10, name="vitres", freq="1xmois", duration=45, prio=2)  # seuil 15,2 j
    sel = select_daily(fillers + [big], TODAY, s)
    assert "vitres" not in names(sel)
    assert not sel.overdue_ids


def test_threshold_is_relative_to_frequency():
    s = PlanSettings()
    # 4 jours de retard : dépasse le seuil d'une hebdomadaire (3,5 j), pas celui d'une mensuelle.
    weekly = late_by(4, name="hebdo", freq="1xsemaine", duration=30)
    monthly = late_by(4, name="mensuelle", freq="1xmois", duration=30)
    sel = select_daily([weekly, monthly], TODAY, s)
    assert weekly.id in sel.overdue_ids
    assert monthly.id not in sel.overdue_ids


def test_only_one_big_overdue_task_forced_per_day_most_overdue_first():
    s = PlanSettings(daily_budget=30)
    a = late_by(40, name="a", freq="1xmois", duration=40)    # 40 / 15,2 ≈ 2,6
    b = late_by(100, name="b", freq="1xmois", duration=40)   # plafonné à 30 j : 100 / 15,2 ≈ 6,6
    sel = select_daily([a, b], TODAY, s)
    assert sel.overdue_ids == {b.id}
    assert names(sel) == ["b"]


def test_small_overdue_tasks_are_all_forced():
    s = PlanSettings(daily_budget=10)
    smalls = [late_by(5, name=f"s{i}", freq="1xjour", duration=5) for i in range(6)]
    sel = select_daily(smalls, TODAY, s)
    assert len(sel.overdue_ids) == 6


def test_overdue_forced_task_respects_prereq():
    wash = chore("lessive", freq="1xan", done=TODAY - timedelta(days=10))
    putaway = late_by(10, name="ranger", freq="1xsemaine", prereq_id=wash.id)
    assert "ranger" not in names(select_daily([wash, putaway], TODAY, PlanSettings()))
