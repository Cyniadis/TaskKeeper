"""Routes web : « Aujourd'hui » et « Courses » sont réels ; les autres pages sont à venir."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..deps import Services, get_services, get_today
from ..domain.grocery import GroceryState
from ..services.plan_service import weekend_date
from ..ui_format import format_date_fr, format_date_short_fr

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["date_fr"] = format_date_fr
templates.env.filters["date_short_fr"] = format_date_short_fr

router = APIRouter()

_TABS = [
    ("today", "/", "Aujourd'hui"),
    ("groceries", "/courses", "Courses"),
    ("library", "/bibliotheque", "Bibliothèque"),
    ("onetime", "/ponctuelles", "Ponctuelles"),
    ("settings", "/parametres", "Paramètres"),
]


def _placeholder(request: Request, active: str, title: str, today: date) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "placeholder.html",
        {"tabs": _TABS, "active": active, "title": title, "today": today},
    )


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


# -- pages à venir -------------------------------------------------------------

@router.get("/bibliotheque", response_class=HTMLResponse)
def library_page(request: Request, today: date = Depends(get_today)):
    return _placeholder(request, "library", "Bibliothèque", today)


@router.get("/ponctuelles", response_class=HTMLResponse)
def onetime_page(request: Request, today: date = Depends(get_today)):
    return _placeholder(request, "onetime", "Tâches ponctuelles", today)


@router.get("/parametres", response_class=HTMLResponse)
def settings_page(request: Request, today: date = Depends(get_today)):
    return _placeholder(request, "settings", "Paramètres", today)


@router.get("/health")
def health():
    return {"status": "ok"}
