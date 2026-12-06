"""Routes web : seule la page « Paramètres » est encore à venir."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from ..deps import Services, get_services, get_today
from ..domain.frequency import Period
from ..domain.grocery import GroceryState
from ..domain.settings import settings_to_form
from ..domain.task import Task
from ..persistence.backup import MAX_BYTES, BackupError
from ..services import calendar_service
from ..services.plan_service import weekend_date
from ..services.task_service import SORTS, WEEKDAYS_FR, TaskInput
from ..ui_format import format_date_fr, format_date_short_fr

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
STATIC_DIR = Path(__file__).parent / "static"


def _asset_version() -> str:
    """Date de modification de app.css : sert à contourner le cache du navigateur."""
    try:
        return str(int((STATIC_DIR / "css" / "app.css").stat().st_mtime))
    except OSError:
        return "0"


templates.env.globals["asset_v"] = _asset_version()
templates.env.filters["date_fr"] = format_date_fr
templates.env.filters["date_short_fr"] = format_date_short_fr

router = APIRouter()

_TABS = [
    ("today", "/", "Aujourd'hui"),
    ("calendar", "/calendrier", "Calendrier"),
    ("groceries", "/courses", "Courses"),
    ("library", "/bibliotheque", "Bibliothèque"),
    ("onetime", "/ponctuelles", "Ponctuelles"),
    ("settings", "/parametres", "Paramètres"),
]


# -- Aujourd'hui -------------------------------------------------------------

def _plan_partial(request: Request, services: Services, today: date) -> HTMLResponse:
    """Fragment #plan : renvoyé tel quel après chaque action HTMX."""
    return templates.TemplateResponse(
        request, "_plan.html", {"view": services.plan.get_view(today), "today": today}
    )


@router.get("/", response_class=HTMLResponse)
def today_page(
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    return templates.TemplateResponse(
        request,
        "today.html",
        {
            "tabs": _TABS, "active": "today", "title": "Aujourd'hui", "today": today,
            "view": services.plan.get_view(today),
        },
    )


@router.post("/plan/generate", response_class=HTMLResponse)
def plan_generate(
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.plan.generate(today)
    return _plan_partial(request, services, today)


@router.post("/plan/toggle/{task_id}", response_class=HTMLResponse)
def plan_toggle(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.plan.toggle(task_id)
    return _plan_partial(request, services, today)


@router.post("/plan/done-today/{task_id}", response_class=HTMLResponse)
def plan_done_today(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.plan.mark_done_today(task_id, today)
    return _plan_partial(request, services, today)


@router.post("/plan/reschedule/{task_id}", response_class=HTMLResponse)
def plan_reschedule(
    task_id: str,
    request: Request,
    when: str = Form(...),
    day: str = Form(""),
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    """when : today | weekend | next | date (avec `day` au format AAAA-MM-JJ)."""
    task = services.tasks.get(task_id)
    target: date | None = None
    if when == "today":
        target = today
    elif when == "weekend":
        target = weekend_date(today)
    elif when == "next" and task is not None:
        target = services.plan.next_due(task, today)
    elif when == "date":
        try:
            target = date.fromisoformat(day)
        except ValueError:
            target = None
    if target is not None:
        services.plan.reschedule(task_id, target, today)
    return _plan_partial(request, services, today)


@router.post("/plan/skip/{task_id}", response_class=HTMLResponse)
def plan_skip(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.plan.skip(task_id, today)
    return _plan_partial(request, services, today)


@router.post("/plan/unschedule/{task_id}", response_class=HTMLResponse)
def plan_unschedule(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.plan.unschedule(task_id)
    return _plan_partial(request, services, today)


# -- Calendrier (lecture seule) ------------------------------------------------

_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"]


def _parse_day(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


@router.get("/calendrier", response_class=HTMLResponse)
def calendar_page(
    request: Request,
    vue: str = "mois",
    date_: str = Query("", alias="date"),
    jour: str = "",
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    anchor = _parse_day(date_) or today
    cal = calendar_service.build(services.tasks.get_all(), today, vue, anchor)
    selected = _parse_day(jour) or today
    selected_day = next((d for w in cal.weeks for d in w if d.date == selected), None)
    if cal.view == "semaine":
        first, last = cal.start, cal.end
        label = (f"{first.day} {_MONTHS[first.month - 1]} – {last.day} {_MONTHS[last.month - 1]} {last.year}"
                 if first.month != last.month else
                 f"{first.day} – {last.day} {_MONTHS[last.month - 1]} {last.year}")
    else:
        label = f"{_MONTHS[anchor.month - 1].capitalize()} {anchor.year}"
    return templates.TemplateResponse(
        request,
        "calendar.html",
        {
            "tabs": _TABS, "active": "calendar", "title": "Calendrier", "today": today,
            "cal": cal, "label": label, "views": calendar_service.VIEWS,
            "selected_day": selected_day, "weekdays": [w[:3].capitalize() for w in WEEKDAYS_FR],
        },
    )


# -- Courses -----------------------------------------------------------------------

_GROCERY_GROUPS = [
    (GroceryState.TO_BUY, "À acheter"),
    (GroceryState.BOUGHT, "Acheté"),
    (GroceryState.NOT_TO_BUY, "Ne pas acheter"),
]


def _grocery_mode(mode: str) -> str:
    """'list' (gestion de la liste) ou 'shop' (mode courses : « ne pas acheter » masqué)."""
    return mode if mode in ("list", "shop") else "list"


def _groceries_context(services: Services, mode: str) -> dict:
    mode = _grocery_mode(mode)
    items = services.grocery.list_items()
    groups = [
        (state, label, [g for g in items if g.state is state])
        for state, label in _GROCERY_GROUPS
        if not (mode == "shop" and state is GroceryState.NOT_TO_BUY)
    ]
    return {"mode": mode, "groups": groups, "total": len(items)}


def _groceries_partial(request: Request, services: Services, mode: str) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "_groceries.html", _groceries_context(services, mode)
    )


@router.get("/courses", response_class=HTMLResponse)
def groceries_page(
    request: Request,
    mode: str = "list",
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    return templates.TemplateResponse(
        request,
        "groceries.html",
        {
            "tabs": _TABS, "active": "groceries", "title": "Courses", "today": today,
            **_groceries_context(services, mode),
        },
    )


@router.get("/courses/view", response_class=HTMLResponse)
def groceries_view(
    request: Request, mode: str = "list", services: Services = Depends(get_services)
):
    return _groceries_partial(request, services, mode)


@router.post("/courses/add", response_class=HTMLResponse)
def groceries_add(
    request: Request,
    name: str = Form(""),
    mode: str = Form("list"),
    services: Services = Depends(get_services),
):
    services.grocery.add(name)
    return _groceries_partial(request, services, mode)


@router.post("/courses/state/{item_id}", response_class=HTMLResponse)
def groceries_set_state(
    item_id: str,
    request: Request,
    state: str = Form(...),
    mode: str = Form("list"),
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    try:
        new_state = GroceryState(state)
    except ValueError:
        new_state = None
    if new_state is not None:
        services.grocery.set_state(item_id, new_state, today)
    return _groceries_partial(request, services, mode)


@router.post("/courses/rename/{item_id}", response_class=HTMLResponse)
def groceries_rename(
    item_id: str,
    request: Request,
    name: str = Form(""),
    mode: str = Form("list"),
    services: Services = Depends(get_services),
):
    services.grocery.rename(item_id, name)
    return _groceries_partial(request, services, mode)


@router.post("/courses/delete/{item_id}", response_class=HTMLResponse)
def groceries_delete(
    item_id: str,
    request: Request,
    mode: str = Form("list"),
    services: Services = Depends(get_services),
):
    services.grocery.remove(item_id)
    return _groceries_partial(request, services, mode)


# -- Bibliothèque, ponctuelles et fiche d'édition ---------------------------------------

ICON_SUGGESTIONS = ["🍴", "👕", "🛏", "🛋️", "🌱", "🚘", "😺", "📞", "🧹", "🧺", "🛁", "🪟", "🗑️", "🛒", "📦", "🔧"]


def _back(back: str) -> str:
    """Écran à rafraîchir après une action de la fiche : 'library' ou 'onetime'."""
    return back if back in ("library", "onetime") else "library"


def _library_context(
    services: Services, today: date, q: str = "", sort: str = "name", late: str = "",
    clear_modal: bool = False,
) -> dict:
    sort = sort if sort in SORTS else "name"
    return {
        "rows": services.task.library(today, q, sort, late_only=bool(late)),
        "q": q, "sort": sort, "late": bool(late), "sorts": SORTS, "weekdays": WEEKDAYS_FR,
        "today": today, "clear_modal": clear_modal,
    }


def _onetime_context(services: Services, today: date, clear_modal: bool = False) -> dict:
    todo, done = services.task.onetime()
    return {"todo": todo, "done": done, "today": today, "clear_modal": clear_modal}


def _screen_partial(
    request: Request, services: Services, today: date, back: str,
    q: str = "", sort: str = "name", late: str = "", clear_modal: bool = True,
) -> HTMLResponse:
    """Fragment de l'écran d'où la fiche a été ouverte (renvoyé après chaque action)."""
    if _back(back) == "onetime":
        return templates.TemplateResponse(
            request, "_onetime.html", _onetime_context(services, today, clear_modal)
        )
    return templates.TemplateResponse(
        request, "_library.html", _library_context(services, today, q, sort, late, clear_modal)
    )


def _input_from_task(task: Task) -> TaskInput:
    freq = task.frequency_obj
    return TaskInput(
        kind=task.kind.value, id=task.id, name=task.name, icon=task.icon,
        duration=str(task.duration), freq_count=str(freq.count), freq_period=freq.period.value,
        initial_priority=f"{task.initial_priority:g}",
        preferred_weekday="" if task.preferred_weekday is None else str(task.preferred_weekday),
        prereq_id=task.prereq_id or "", prereq_window_days=str(task.prereq_window_days),
        done_date=task.done_date.isoformat() if task.done_date and task.is_recurring else "",
        due_date=task.due_override.isoformat() if task.due_override and not task.is_recurring else "",
    )


def _modal(
    request: Request, services: Services, today: date, back: str,
    data: TaskInput, errors: dict[str, str] | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "_task_modal.html",
        {
            "d": data, "errors": errors or {}, "is_new": not data.id, "back": _back(back),
            "options": services.task.recurring_options(data.id),
            "weekdays": list(enumerate(WEEKDAYS_FR)),
            "periods": [p.value for p in Period], "icons": ICON_SUGGESTIONS, "today": today,
        },
    )


@router.get("/bibliotheque", response_class=HTMLResponse)
def library_page(
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    return templates.TemplateResponse(
        request,
        "library.html",
        {
            "tabs": _TABS, "active": "library", "title": "Bibliothèque",
            **_library_context(services, today),
        },
    )


@router.get("/bibliotheque/liste", response_class=HTMLResponse)
def library_list(
    request: Request,
    q: str = "",
    sort: str = "name",
    late: str = "",
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    """Liste seule (recherche / tri / filtre) : remplace le contenu de #library-list."""
    return templates.TemplateResponse(
        request, "_library_list.html", _library_context(services, today, q, sort, late)
    )


@router.get("/ponctuelles", response_class=HTMLResponse)
def onetime_page(
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    return templates.TemplateResponse(
        request,
        "onetime.html",
        {
            "tabs": _TABS, "active": "onetime", "title": "Tâches ponctuelles",
            **_onetime_context(services, today),
        },
    )


@router.get("/taches/new", response_class=HTMLResponse)
def task_new(
    request: Request,
    kind: str = "recurring",
    back: str = "library",
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    kind = "onetime" if kind == "onetime" else "recurring"
    return _modal(request, services, today, back, TaskInput(kind=kind))


@router.get("/taches/{task_id}/edit", response_class=HTMLResponse)
def task_edit(
    task_id: str,
    request: Request,
    back: str = "library",
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    task = services.task.get(task_id)
    if task is None:
        return _screen_partial(request, services, today, back)
    return _modal(request, services, today, back, _input_from_task(task))


@router.post("/taches/save", response_class=HTMLResponse)
def task_save(
    request: Request,
    id: str = Form(""),
    kind: str = Form("recurring"),
    back: str = Form("library"),
    name: str = Form(""),
    icon: str = Form(""),
    duration: str = Form("10"),
    freq_count: str = Form("1"),
    freq_period: str = Form("semaine"),
    initial_priority: str = Form("5"),
    preferred_weekday: str = Form(""),
    prereq_id: str = Form(""),
    prereq_window_days: str = Form("1"),
    done_date: str = Form(""),
    due_date: str = Form(""),
    q: str = Form(""),
    sort: str = Form("name"),
    late: str = Form(""),
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    data = TaskInput(
        kind=kind, id=id, name=name, icon=icon, duration=duration, freq_count=freq_count,
        freq_period=freq_period, initial_priority=initial_priority,
        preferred_weekday=preferred_weekday, prereq_id=prereq_id,
        prereq_window_days=prereq_window_days, done_date=done_date, due_date=due_date,
    )
    result = services.task.save(data, today)
    if not result.ok:
        # On garde la fiche ouverte, avec les erreurs, sans toucher à la liste.
        response = _modal(request, services, today, back, data, result.errors)
        response.headers["HX-Retarget"] = "#task-modal"
        response.headers["HX-Reswap"] = "innerHTML"
        return response
    return _screen_partial(request, services, today, back, q, sort, late)


@router.post("/taches/{task_id}/delete", response_class=HTMLResponse)
def task_delete(
    task_id: str,
    request: Request,
    back: str = Form("library"),
    q: str = Form(""),
    sort: str = Form("name"),
    late: str = Form(""),
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.task.delete(task_id)
    return _screen_partial(request, services, today, back, q, sort, late)


@router.post("/taches/{task_id}/add-today", response_class=HTMLResponse)
def task_add_today(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    """Ponctuelle : l'imposer aujourd'hui (elle rejoint la liste du jour si elle existe)."""
    task = services.task.get(task_id)
    if task is not None and not task.is_recurring and not task.is_finished:
        services.plan.reschedule(task_id, today, today)
    return _screen_partial(request, services, today, "onetime", clear_modal=False)


@router.post("/taches/{task_id}/reopen", response_class=HTMLResponse)
def task_reopen(
    task_id: str,
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    services.task.reopen(task_id)
    return _screen_partial(request, services, today, "onetime", clear_modal=False)


# -- Paramètres et sauvegarde ----------------------------------------------------------

def _settings_context(
    services: Services, values: dict[str, str] | None = None,
    errors: dict[str, str] | None = None, message: str | None = None, oob: bool = False,
) -> dict:
    return {
        "v": values if values is not None else settings_to_form(services.settings_service.get()),
        "errors": errors or {}, "message": message, "oob": oob,
    }


def _settings_partial(request: Request, services: Services, **kwargs) -> HTMLResponse:
    return templates.TemplateResponse(request, "_settings_form.html", _settings_context(services, **kwargs))


def _backup_partial(
    request: Request, services: Services, summary=None, error: str | None = None,
) -> HTMLResponse:
    context = {"summary": summary, "restore_error": error, "refresh_settings": summary is not None}
    if summary is not None:
        # Les réglages restaurés remplacent ceux affichés (échange hors-cible).
        context.update(_settings_context(services, oob=True))
    return templates.TemplateResponse(request, "_backup.html", context)


@router.get("/parametres", response_class=HTMLResponse)
def settings_page(
    request: Request,
    services: Services = Depends(get_services),
    today: date = Depends(get_today),
):
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "tabs": _TABS, "active": "settings", "title": "Paramètres", "today": today,
            "summary": None, "restore_error": None, "refresh_settings": False,
            **_settings_context(services),
        },
    )


@router.post("/parametres/save", response_class=HTMLResponse)
def settings_save(
    request: Request,
    daily_budget: str = Form(""),
    flexibility_pct: str = Form(""),
    priority_mode: str = Form(""),
    lateness_speed: str = Form(""),
    proportional_factor: str = Form(""),
    proportional_cap: str = Form(""),
    weekday_bonus: str = Form(""),
    advance_days: str = Form(""),
    overdue_factor: str = Form(""),
    overdue_min_days: str = Form(""),
    overdue_max_days: str = Form(""),
    big_task_minutes: str = Form(""),
    max_big_overdue_per_day: str = Form(""),
    services: Services = Depends(get_services),
):
    raw = {
        "daily_budget": daily_budget, "flexibility_pct": flexibility_pct,
        "priority_mode": priority_mode, "lateness_speed": lateness_speed,
        "proportional_factor": proportional_factor, "proportional_cap": proportional_cap,
        "weekday_bonus": weekday_bonus, "advance_days": advance_days,
        "overdue_factor": overdue_factor, "overdue_min_days": overdue_min_days,
        "overdue_max_days": overdue_max_days, "big_task_minutes": big_task_minutes,
        "max_big_overdue_per_day": max_big_overdue_per_day,
    }
    result = services.settings_service.save(raw)
    if not result.ok:
        # On renvoie ce que la personne a tapé, avec les erreurs ; rien n'est enregistré.
        return _settings_partial(request, services, values=raw, errors=result.errors)
    return _settings_partial(
        request, services,
        message="Enregistré. Régénérez la liste du jour pour en tenir compte.",
    )


@router.post("/parametres/reset", response_class=HTMLResponse)
def settings_reset(request: Request, services: Services = Depends(get_services)):
    services.settings_service.reset()
    return _settings_partial(request, services, message="Valeurs par défaut rétablies.")


@router.get("/parametres/export")
def backup_export(
    services: Services = Depends(get_services), today: date = Depends(get_today)
):
    return Response(
        content=services.backup.export_json(today),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{services.backup.filename(today)}"'},
    )


@router.post("/parametres/import", response_class=HTMLResponse)
def backup_import(
    request: Request,
    file: UploadFile = File(...),
    services: Services = Depends(get_services),
):
    payload = file.file.read(MAX_BYTES + 1)
    try:
        summary = services.backup.restore_from(payload)
    except BackupError as error:
        return _backup_partial(request, services, error=str(error))
    return _backup_partial(request, services, summary=summary)


@router.get("/health")
def health():
    return {"status": "ok"}
