"""0.0.4 categories: Grocery, Fuel, Food, Snacks, Medicine, P2P on top; pictures; More; old names."""
from emergerpay.core.categories import TOP_COUNT
from emergerpay.core.service import PaymentService
from emergerpay.core.storage import Storage

TOP = ["Grocery", "Fuel", "Food", "Snacks", "Medicine", "P2P"]


def names(cats):
    return [c.name for c in cats]


def test_new_install_has_the_six_on_top():
    db = Storage()
    assert names(db.top_categories()) == TOP
    assert "Hospital" in names(db.list_categories()[TOP_COUNT:])
    assert db.find_category("Groceries").name == "Grocery"            # old names still found
    assert db.find_category("Food & Dining").name == "Food"
    assert db.find_category("Health").name == "Hospital"


def _old_phone():
    """A database as 0.0.3 left it: old names, a user category, expenses, no new ones."""
    db = Storage()
    with db.tx() as c:
        c.execute("DELETE FROM meta WHERE key='categories_v2'")
        c.execute("UPDATE category SET name='Groceries', icon='🛒' WHERE name='Grocery'")
        c.execute("UPDATE category SET name='Food & Dining' WHERE name='Food'")
        c.execute("UPDATE category SET name='Health' WHERE name='Hospital'")
        c.execute("DELETE FROM category WHERE name IN ('Snacks', 'Medicine', 'P2P')")
        c.execute("INSERT INTO category(name, icon, color, sort_order) VALUES ('recharge', '', '#123456', 2)")
    svc = PaymentService(db)
    rent = db.find_category("Rent")
    p = svc.record_cash("500", rent.id, reason="Rent")
    groceries = db.find_category("Groceries")
    q = svc.record_cash("90", groceries.id, reason="Veg")
    return db, p.id, q.id


def test_old_phone_is_updated_once_and_keeps_expenses():
    db, rent_pay, veg_pay = _old_phone()
    with db.tx() as c:
        Storage._categories_v2(c)
    cats = db.list_categories()
    assert names(cats[:TOP_COUNT]) == TOP
    assert {"Hospital", "Rent", "recharge"} <= set(names(cats[TOP_COUNT:]))
    assert db.get_payment(veg_pay).category_name == "Grocery"          # same category, new name
    assert db.get_payment(rent_pay).category_name == "Rent"
    assert db.find_category("Grocery").icon == "cart"                  # picture set
    # running again changes nothing (a later reorder by the user is kept)
    db.move_category(db.find_category("recharge").id, 0)
    with db.tx() as c:
        Storage._categories_v2(c)
    assert db.list_categories()[0].name == "recharge"


def test_move_to_top_and_order():
    db = Storage()
    hosp = db.find_category("Hospital")
    db.move_category(hosp.id, TOP_COUNT - 1)
    top = names(db.top_categories())
    assert top[-1] == "Hospital" and "P2P" not in top                  # P2P moves into More
    assert db.list_categories()[TOP_COUNT].name == "P2P"
    db.move_category(db.find_category("Snacks").id, 0)
    assert names(db.top_categories())[0] == "Snacks"


def test_add_and_edit_with_picture_and_colour():
    db = Storage()
    svc = PaymentService(db)
    tea = svc.add_category("Tea", icon="coffee", color="#C98A2E")
    assert (tea.icon, tea.color) == ("coffee", "#C98A2E")
    svc.edit_category(tea.id, "Tea & coffee", icon="cookie", color="#3A9E86", business=True)
    t = db.get_category(tea.id)
    assert (t.name, t.icon, t.color, t.business) == ("Tea & coffee", "cookie", "#3A9E86", True)
    svc.remove_category(t.id)
    back = svc.add_category("Tea & coffee", icon="coffee")
    assert back.id == t.id and not back.is_hidden

