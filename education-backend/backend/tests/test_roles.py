"""Role checks on the server, and the "exactly one matching role row" rule."""
import pytest
from sqlalchemy import select

from app.core.models import ROLE_TABLES, Role, User
from app.core.seed import seed_demo_users
from app.config import settings
from tests.conftest import SITE_OF, bearer, login

TEST_PASSWORDS = {f"demo_password_{r.value.lower()}": f"Demo-{r.value}-pass-1" for r in Role}


@pytest.mark.parametrize("role", list(Role))
def test_professor_only_route_allows_only_professors(client, make_user, role):
    user = make_user(role)
    token = login(client, SITE_OF[role], user.email).json()["access_token"]

    response = client.get("/test/campus/professor-only", headers=bearer(token))

    assert response.status_code == (200 if role == Role.PROFESSOR else 403)


@pytest.mark.parametrize("role", list(Role))
def test_security_only_route_allows_only_security(client, make_user, role):
    user = make_user(role)
    token = login(client, SITE_OF[role], user.email).json()["access_token"]

    response = client.get("/test/safety/security-only", headers=bearer(token))

    assert response.status_code == (200 if role == Role.SECURITY else 403)


def test_every_user_has_exactly_one_role_row_matching_their_role(db, make_user):
    seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    for role in Role:
        make_user(role)

    users = db.scalars(select(User)).all()
    assert len(users) == 10
    for user in users:
        tables_with_a_row = [r for r, (table, _) in ROLE_TABLES.items() if db.get(table, user.user_id)]
        assert tables_with_a_row == [Role(user.role)], user.email
