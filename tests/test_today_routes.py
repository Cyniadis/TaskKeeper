from datetime import date, timedelta

from app.domain.task import Task, TaskKind

TODAY = date(2026, 11, 28)


def add(services, name="Vaisselle", **kw) -> Task:
    kw.setdefault("created_date", TODAY)
    t = Task(name=name, duration=10, icon="🍴", **kw)
    services.tasks.add(t)
    return t


def test_empty_state_offers_generation(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Générer la liste du jour" in r.text
    assert "samedi 28 novembre 2026" in r.text


def test_generate_renders_the_list(client, services):
    add(services, "Vaisselle")
    r = client.post("/plan/generate")
    assert r.status_code == 200
    assert 'id="plan"' in r.text and "Vaisselle" in r.text
    assert "<html" not in r.text  # fragment, pas page complète
    assert "Vaisselle" in client.get("/").text  # persistée


def test_toggle_checks_and_unchecks(client, services):
    t = add(services)
    client.post("/plan/generate")
    r = client.post(f"/plan/toggle/{t.id}")
    assert "checked" in r.text and "line-through" in r.text
    assert services.tasks.get(t.id).done_date == TODAY
    r = client.post(f"/plan/toggle/{t.id}")
    assert "line-through" not in r.text


def test_stale_banner_and_done_today_link(client, services, clock):
    t = add(services, created_date=TODAY - timedelta(days=1))
    clock["today"] = TODAY - timedelta(days=1)
    client.post("/plan/generate")
    client.post(f"/plan/toggle/{t.id}")

    clock["today"] = TODAY
    page = client.get("/").text
    assert "Cette liste date du" in page and "vendredi 27 novembre 2026" in page
    assert "c'était aujourd'hui" in page

    client.post(f"/plan/done-today/{t.id}")
    assert services.tasks.get(t.id).done_date == TODAY


def test_reschedule_variants(client, services):
    t = add(services, frequency="1xsemaine", done_date=TODAY - timedelta(days=2))
    client.post("/plan/generate")

    client.post(f"/plan/reschedule/{t.id}", data={"when": "today"})
    assert services.tasks.get(t.id).due_override == TODAY
    assert "reporté" in client.get("/").text

    client.post(f"/plan/reschedule/{t.id}", data={"when": "weekend"})
    assert services.tasks.get(t.id).due_override == date(2026, 11, 28)

    client.post(f"/plan/reschedule/{t.id}", data={"when": "next"})
    assert services.tasks.get(t.id).due_override == TODAY + timedelta(days=7)

    client.post(f"/plan/reschedule/{t.id}", data={"when": "date", "day": "2026-12-15"})
    assert services.tasks.get(t.id).due_override == date(2026, 12, 15)
    assert t.name not in client.get("/").text.split('id="plan"', 1)[1]


def test_invalid_reschedule_date_is_ignored(client, services):
    t = add(services)
    client.post("/plan/generate")
    r = client.post(f"/plan/reschedule/{t.id}", data={"when": "date", "day": "pas-une-date"})
    assert r.status_code == 200
    assert services.tasks.get(t.id).due_override is None


def test_skip_and_unschedule_routes(client, services):
    rec = add(services, "recurrente", frequency="1xsemaine")
    one = add(services, "ponctuelle", kind=TaskKind.ONETIME, due_override=TODAY)
    client.post("/plan/generate")
    page = client.get("/").text
    assert "recurrente" in page and "ponctuelle" in page and "badge-info" in page

    client.post(f"/plan/skip/{rec.id}")
    client.post(f"/plan/unschedule/{one.id}")
    after = client.get("/").text
    assert "recurrente" not in after and ">ponctuelle<" not in after


def test_unknown_task_ids_do_not_crash(client):
    client.post("/plan/generate")
    for path in ("/plan/toggle/zzz", "/plan/skip/zzz", "/plan/unschedule/zzz", "/plan/done-today/zzz"):
        assert client.post(path).status_code == 200
    assert client.post("/plan/reschedule/zzz", data={"when": "today"}).status_code == 200
