from datetime import date

from app.domain.grocery import GroceryItem, GroceryState
from app.services.grocery_service import MAX_NAME_LENGTH, clean_name

TODAY = date(2026, 11, 28)


def names(services):
    return [g.name for g in services.grocery.list_items()]


# -- domaine ---------------------------------------------------------------------

def test_set_state_bought_records_date_and_other_states_keep_it():
    g = GroceryItem(name="Riz")
    g.set_state(GroceryState.BOUGHT, TODAY)
    assert g.state is GroceryState.BOUGHT and g.last_bought_date == TODAY
    g.set_state(GroceryState.TO_BUY, date(2026, 12, 5))
    assert g.state is GroceryState.TO_BUY and g.last_bought_date == TODAY
    g.set_state(GroceryState.NOT_TO_BUY, date(2026, 12, 5))
    assert g.last_bought_date == TODAY


# -- service -----------------------------------------------------------------------

def test_clean_name():
    assert clean_name("  Pommes   de  terre ") == "Pommes de terre"
    assert clean_name("   ") == ""
    assert len(clean_name("x" * 500)) == MAX_NAME_LENGTH


def test_add_and_blank_names(services):
    assert services.grocery.add("Lait").name == "Lait"
    assert services.grocery.add("   ") is None
    assert names(services) == ["Lait"]


def test_add_existing_name_resets_to_buy_instead_of_duplicating(services):
    first = services.grocery.add("Riz")
    services.grocery.set_state(first.id, GroceryState.BOUGHT, TODAY)
    again = services.grocery.add("  riz ")
    assert again.id == first.id
    assert len(services.groceries.get_all()) == 1
    reloaded = services.groceries.get(first.id)
    assert reloaded.state is GroceryState.TO_BUY
    assert reloaded.last_bought_date == TODAY  # l'historique d'achat est conservé


def test_list_is_sorted_by_state_then_name(services):
    for n in ("Zeste", "Éclair", "Avoine", "Beurre"):
        services.grocery.add(n)
    by_name = {g.name: g.id for g in services.groceries.get_all()}
    services.grocery.set_state(by_name["Beurre"], GroceryState.BOUGHT, TODAY)
    services.grocery.set_state(by_name["Zeste"], GroceryState.NOT_TO_BUY, TODAY)
    assert names(services) == ["Avoine", "Éclair", "Beurre", "Zeste"]


def test_rename_ignores_blank_and_unknown(services):
    g = services.grocery.add("Lait")
    services.grocery.rename(g.id, "   ")
    assert names(services) == ["Lait"]
    services.grocery.rename(g.id, "Lait d'avoine")
    assert names(services) == ["Lait d'avoine"]
    services.grocery.rename("zzz", "x")
    assert names(services) == ["Lait d'avoine"]


def test_remove_and_unknown_ids_do_not_crash(services):
    g = services.grocery.add("Lait")
    services.grocery.remove("zzz")
    services.grocery.set_state("zzz", GroceryState.BOUGHT, TODAY)
    services.grocery.remove(g.id)
    assert names(services) == []


# -- routes ------------------------------------------------------------------------

def test_page_renders_empty_state(client):
    r = client.get("/courses")
    assert r.status_code == 200
    assert "Aucun article pour l'instant" in r.text
    assert 'id="groceries"' in r.text and "<html" in r.text


def test_add_via_form_returns_fragment_with_item(client, services):
    r = client.post("/courses/add", data={"name": "Tomates", "mode": "list"})
    assert r.status_code == 200
    assert "<html" not in r.text and 'id="groceries"' in r.text
    assert "Tomates" in r.text
    assert names(services) == ["Tomates"]


def test_add_blank_is_ignored(client, services):
    client.post("/courses/add", data={"name": "   "})
    assert names(services) == []


def test_state_buttons_set_state_and_show_last_bought_date(client, services):
    g = services.grocery.add("Pâtes")
    r = client.post(f"/courses/state/{g.id}", data={"state": "bought"})
    assert services.groceries.get(g.id).state is GroceryState.BOUGHT
    assert "sam. 28 nov." in r.text and "line-through" in r.text
    client.post(f"/courses/state/{g.id}", data={"state": "not_to_buy"})
    assert services.groceries.get(g.id).state is GroceryState.NOT_TO_BUY


def test_invalid_state_is_ignored(client, services):
    g = services.grocery.add("Pâtes")
    r = client.post(f"/courses/state/{g.id}", data={"state": "n_importe_quoi"})
    assert r.status_code == 200
    assert services.groceries.get(g.id).state is GroceryState.TO_BUY


def test_shop_mode_hides_not_to_buy_and_uses_checkboxes(client, services):
    a = services.grocery.add("Pain")
    b = services.grocery.add("Caviar")
    services.grocery.set_state(b.id, GroceryState.NOT_TO_BUY, TODAY)

    shop = client.get("/courses?mode=shop").text
    assert "Pain" in shop and "Caviar" not in shop
    assert 'type="checkbox"' in shop and "Mode courses" in shop

    lst = client.get("/courses").text
    assert "Pain" in lst and "Caviar" in lst
    assert f'hx-post="/courses/state/{a.id}"' in lst


def test_shop_mode_checkbox_toggles_between_to_buy_and_bought(client, services):
    g = services.grocery.add("Pain")
    page = client.get("/courses?mode=shop").text
    assert '"state": "bought"' in page  # cocher => acheté
    client.post(f"/courses/state/{g.id}", data={"state": "bought", "mode": "shop"})
    after = client.get("/courses?mode=shop").text
    assert "checked" in after and '"state": "to_buy"' in after  # décocher => à acheter


def test_mode_is_kept_after_actions(client, services):
    r = client.post("/courses/add", data={"name": "Pain", "mode": "shop"})
    assert 'hx-vals=\'{"mode": "shop"}\'' in r.text


def test_unknown_mode_falls_back_to_list(client):
    assert 'hx-vals=\'{"mode": "list"}\'' in client.get("/courses?mode=bidon").text
    assert 'hx-vals=\'{"mode": "list"}\'' in client.get("/courses/view?mode=bidon").text


def test_view_fragment_for_mode_switch(client, services):
    services.grocery.add("Pain")
    r = client.get("/courses/view?mode=shop")
    assert r.status_code == 200 and "<html" not in r.text
    assert 'type="checkbox"' in r.text


def test_rename_and_delete_routes(client, services):
    g = services.grocery.add("Lait")
    client.post(f"/courses/rename/{g.id}", data={"name": "Lait d'avoine"})
    assert names(services) == ["Lait d'avoine"]
    client.post(f"/courses/delete/{g.id}")
    assert names(services) == []
    assert client.post("/courses/delete/zzz").status_code == 200
    assert client.post("/courses/rename/zzz", data={"name": "x"}).status_code == 200


def test_names_are_html_escaped(client, services):
    services.grocery.add('<script>alert("x")</script>')
    page = client.get("/courses").text
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page


def test_not_to_buy_group_is_collapsed_details(client, services):
    g = services.grocery.add("Caviar")
    services.grocery.set_state(g.id, GroceryState.NOT_TO_BUY, TODAY)
    page = client.get("/courses").text
    assert "Ne pas acheter (1)" in page
    assert "<details class=\"bg-base-100 rounded-box shadow\">" in page
