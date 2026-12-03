from datetime import date

import pytest

from app.domain.settings import PlanSettings, PriorityMode, parse_settings, settings_to_form
from app.domain.task import Task

TODAY = date(2026, 11, 28)


def valid(**kw) -> dict:
    raw = settings_to_form(PlanSettings())
    raw.update(kw)
    return raw


# -- validation -----------------------------------------------------------------------

def test_defaults_round_trip_through_the_form():
    settings, errors = parse_settings(settings_to_form(PlanSettings()))
    assert errors == {} and settings == PlanSettings()


def test_custom_values_round_trip():
    custom = PlanSettings(daily_budget=45, flexibility=0.15, priority_mode=PriorityMode.PROPORTIONAL,
                          lateness_speed=0.75, overdue_min_days=3, overdue_max_days=20)
    settings, errors = parse_settings(settings_to_form(custom))
    assert errors == {} and settings == custom


def test_flexibility_is_entered_in_percent():
    settings, _ = parse_settings(valid(flexibility_pct="25"))
    assert settings.flexibility == 0.25
    assert settings.budget_window() == (45, 75)


def test_decimal_comma_is_accepted():
    settings, errors = parse_settings(valid(lateness_speed="0,75"))
    assert errors == {} and settings.lateness_speed == 0.75


@pytest.mark.parametrize("field,value", [
    ("daily_budget", "5"), ("daily_budget", "601"), ("daily_budget", "abc"), ("daily_budget", ""),
    ("daily_budget", "60.5"), ("flexibility_pct", "51"), ("flexibility_pct", "-1"),
    ("lateness_speed", "nan"), ("lateness_speed", "inf"), ("proportional_cap", "11"),
    ("advance_days", "8"), ("overdue_factor", "0"), ("big_task_minutes", "0"),
    ("max_big_overdue_per_day", "11"),
])
def test_out_of_range_or_malformed_values_are_rejected(field, value):
    settings, errors = parse_settings(valid(**{field: value}))
    assert settings is None and set(errors) == {field}


def test_integer_fields_accept_whole_floats():
    settings, errors = parse_settings(valid(daily_budget="60.0"))
    assert errors == {} and settings.daily_budget == 60


def test_unknown_priority_mode_is_rejected():
    assert "priority_mode" in parse_settings(valid(priority_mode="bidon"))[1]


def test_overdue_max_must_not_be_below_min():
    _, errors = parse_settings(valid(overdue_min_days="10", overdue_max_days="5"))
    assert list(errors) == ["overdue_max_days"]


def test_all_errors_are_reported_together():
    _, errors = parse_settings(valid(daily_budget="x", advance_days="99", priority_mode="?"))
    assert set(errors) == {"daily_budget", "advance_days", "priority_mode"}


# -- service ------------------------------------------------------------------------------

def test_service_saves_only_when_valid(services):
    assert services.settings_service.save(valid(daily_budget="90")).ok
    assert services.settings_service.get().daily_budget == 90
    bad = services.settings_service.save(valid(daily_budget="90", advance_days="99"))
    assert not bad.ok
    assert services.settings_service.get().daily_budget == 90
    assert services.settings_service.get().advance_days == 2  # rien d'écrit à moitié


def test_service_reset(services):
    services.settings_service.save(valid(daily_budget="90"))
    assert services.settings_service.reset() == PlanSettings()
    assert services.settings_service.get() == PlanSettings()


# -- routes ---------------------------------------------------------------------------------

def test_settings_page_shows_current_values(client, services):
    services.settings_service.save(valid(daily_budget="75", flexibility_pct="15"))
    page = client.get("/parametres").text
    assert 'name="daily_budget" value="75"' in page and 'name="flexibility_pct" value="15"' in page
    assert 'id="settings-form"' in page and 'id="backup"' in page and "<html" in page


def test_save_route_persists_and_confirms(client, services):
    r = client.post("/parametres/save", data=valid(daily_budget="90", priority_mode="proportional"))
    assert r.status_code == 200 and "<html" not in r.text
    assert "Enregistré" in r.text and 'role="status"' in r.text
    saved = services.settings_service.get()
    assert saved.daily_budget == 90 and saved.priority_mode is PriorityMode.PROPORTIONAL
    assert '<option value="proportional" selected>' in r.text


def test_save_route_with_errors_keeps_typed_values_and_saves_nothing(client, services):
    r = client.post("/parametres/save", data=valid(daily_budget="9999", weekday_bonus="4"))
    assert 'role="alert"' in r.text and "Budget quotidien : entre 10 et 600." in r.text
    assert 'value="9999"' in r.text and 'value="4"' in r.text
    assert services.settings_service.get() == PlanSettings()


def test_reset_route(client, services):
    services.settings_service.save(valid(daily_budget="90"))
    r = client.post("/parametres/reset")
    assert "Valeurs par défaut" in r.text and 'name="daily_budget" value="60"' in r.text
    assert services.settings_service.get().daily_budget == 60


def test_new_budget_is_used_by_the_daily_plan(client, services):
    client.post("/parametres/save", data=valid(daily_budget="20", flexibility_pct="20"))
    for i in range(6):
        services.tasks.add(Task(name=f"t{i}", duration=10, created_date=TODAY))
    client.post("/plan/generate")
    view = services.plan.get_view(TODAY)
    assert view.budget == 20 and 16 <= view.total_minutes <= 24
