"""支付密码、后台人工核验、原绑定微信扫码及运行期开关。"""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.models.feature_audit import FeatureAudit
from app.models.user import User
from app.services import wechat_auth_service as wechat
from tests.conftest import TEST_PAYMENT_PASSWORD, auth_header, setup_test_payment_password
from tests.test_wechat_auth import (
    _callback,
    _create_binding,
    _mock_identity,
    wechat_configured,  # noqa: F401 - pytest fixture
    wechat_enabled,  # noqa: F401 - pytest fixture
)

STATUS = "/wallet/payment-password"
AUTHORIZE = "/auth/wechat/payment-password/authorize"
POLICY = "/admin/withdrawal-rule/payment-policy"
SETUP = {"current_password": "TestPass123", "payment_password": TEST_PAYMENT_PASSWORD}
WITHDRAWAL = {
    "amount": 10,
    "channel": "ALIPAY",
    "account_name": "测试",
    "account_no": "test-account",
    "payment_password": TEST_PAYMENT_PASSWORD,
}


async def _toggle(client, admin, key, enabled):
    resp = await client.patch(POLICY, json={"key": key, "enabled": enabled}, headers=auth_header(admin))
    assert resp.status_code == 200, resp.text
    assert resp.json()[key] is enabled


async def test_unbound_setup_and_withdrawal(client, registered_user, admin_user):
    headers = auth_header(registered_user)
    user_id = registered_user["user"]["id"]
    assert (await client.get(STATUS, headers=headers)).json()["state"] == "unset"
    funded = await client.post(
        f"/admin/wallets/{user_id}/adjust",
        json={"amount": "60.00", "reason": "测试入账"},
        headers=auth_header(admin_user),
    )
    assert funded.status_code == 200
    pending = await client.post("/withdrawals", headers=headers, json=WITHDRAWAL)
    assert pending.status_code == 409
    invalid = await client.post(STATUS + "/setup", json={**SETUP, "payment_password": "1234ab"}, headers=headers)
    assert invalid.status_code == 422
    assert "1234ab" not in invalid.text
    wrong_login = await client.post(STATUS + "/setup", json={**SETUP, "current_password": "wrong"}, headers=headers)
    assert wrong_login.status_code == 400
    await setup_test_payment_password(client, registered_user)
    assert (await client.post(STATUS + "/setup", json=SETUP, headers=headers)).status_code == 409
    assert (await client.post(AUTHORIZE, headers=headers)).status_code == 400
    omitted = {key: value for key, value in WITHDRAWAL.items() if key != "payment_password"}
    assert (await client.post("/withdrawals", headers=headers, json=omitted)).status_code == 422
    wrong = await client.post("/withdrawals", headers=headers, json={**WITHDRAWAL, "payment_password": "654321"})
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "payment_password_invalid"
    await _toggle(client, admin_user, "payment_password_enabled", False)
    assert not (await client.get(STATUS, headers=headers)).json()["enabled"]
    assert (await client.post("/withdrawals", headers=headers, json=WITHDRAWAL)).status_code == 403
    assert (await client.get("/withdrawals/mine", headers=headers)).json()["total"] == 0
    balance = (await client.get("/wallet", headers=headers)).json()
    assert float(balance["frozen_balance"]) == 0
    assert float(balance["available_balance"]) == 60
    await _toggle(client, admin_user, "payment_password_enabled", True)
    accepted = await client.post("/withdrawals", headers=headers, json=WITHDRAWAL)
    assert accepted.status_code == 201, accepted.text
    assert TEST_PAYMENT_PASSWORD not in accepted.text


async def test_admin_reset_requires_code_and_login(client, registered_user, admin_user, db_session):
    await setup_test_payment_password(client, registered_user)
    headers = auth_header(registered_user)
    user_id = registered_user["user"]["id"]
    reset_url = f"/admin/users/{user_id}/reset-payment-password"
    reason = {"reason": "已核实用户身份"}

    async def reset():
        return await client.post(reset_url, headers=auth_header(admin_user), json=reason)

    assert (await client.post(reset_url, headers=headers, json=reason)).status_code == 403
    for switch in ("payment_password_enabled", "admin_payment_reset_enabled"):
        await _toggle(client, admin_user, switch, False)
        assert (await reset()).status_code == 403
        await _toggle(client, admin_user, switch, True)

    first = await reset()
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "no-store"
    code = first.json()["reset_code"]
    assert len(code) == 12
    assert (await client.get(STATUS, headers=headers)).json()["state"] == "reset_required"
    assert (await client.post("/withdrawals", headers=headers, json=WITHDRAWAL)).status_code == 409
    user = await db_session.get(User, user_id)
    assert not user.payment_password_hash and user.payment_reset_hash != code
    audit = await db_session.scalar(select(FeatureAudit).where(FeatureAudit.feature == "payment_password_reset"))
    assert audit.admin_id == admin_user["user"]["id"] and audit.target_user_id == user_id
    assert audit.reason == reason["reason"]
    user.payment_reset_expires_at = datetime(2020, 1, 1)
    await db_session.commit()
    for data in (SETUP, {**SETUP, "reset_code": code}):
        assert (await client.post(STATUS + "/setup", headers=headers, json=data)).status_code == 400
    code = (await reset()).json()["reset_code"]
    await _toggle(client, admin_user, "admin_payment_reset_enabled", False)
    recovery = {**SETUP, "reset_code": code, "payment_password": "091823"}
    bad_login = {**recovery, "current_password": "wrong"}
    assert (await client.post(STATUS + "/setup", headers=headers, json=bad_login)).status_code == 400
    assert (await client.post(STATUS + "/setup", headers=headers, json=recovery)).status_code == 200
    assert (await client.post(STATUS + "/setup", headers=headers, json=recovery)).status_code == 409
    await db_session.refresh(user)
    assert user.payment_reset_hash is None and user.payment_reset_expires_at is None


async def test_payment_verify_rate_limited(client, registered_user):
    await setup_test_payment_password(client, registered_user)
    for attempt in range(6):
        resp = await client.post(
            "/withdrawals",
            headers=auth_header(registered_user),
            json={**WITHDRAWAL, "payment_password": "555555"},
        )
        assert resp.status_code == (429 if attempt == 5 else 400)
    assert int(resp.headers["retry-after"]) > 0


async def _scan(client, user, monkeypatch, openid):
    auth = await client.post(AUTHORIZE, headers=auth_header(user))
    assert auth.status_code == 200, auth.text
    _mock_identity(monkeypatch, openid=openid)
    response = await _callback(client, auth.json()["state"])
    assert response.status_code == 302
    return response.headers["location"]


@pytest.mark.usefixtures("wechat_enabled")
async def test_payment_wechat_change(
    client,
    registered_user,
    admin_user,
    db_session,
    monkeypatch,
):
    await setup_test_payment_password(client, registered_user)
    headers = auth_header(registered_user)
    await _create_binding(db_session, registered_user["user"]["id"], "original")

    async def change():
        return await client.post(STATUS + "/change", json={"payment_password": "091823"}, headers=headers)

    assert (await change()).status_code == 403
    wrong = await _scan(client, registered_user, monkeypatch, "different")
    assert wrong == "/wallet?wechat_error=payment_wechat_mismatch"
    assert (await change()).status_code == 403
    assert await _scan(client, registered_user, monkeypatch, "original") == ("/wallet?payment_wechat=verified")
    assert (await client.get(STATUS, headers=headers)).json()["change_verified"]
    await _toggle(client, admin_user, "wechat_payment_change_enabled", False)
    assert (await client.post(AUTHORIZE, headers=headers)).status_code == 403
    assert (await change()).status_code == 403
    await _toggle(client, admin_user, "wechat_payment_change_enabled", True)
    assert (await change()).status_code == 403
    await _scan(client, registered_user, monkeypatch, "original")
    for enabled in (False, True):
        updated = await client.put(
            "/admin/site/settings",
            json={"site_name": "扫码测试", "wechat_auth_enabled": enabled},
            headers=auth_header(admin_user),
        )
        assert updated.status_code == 200
    assert (await change()).status_code == 403
    await _scan(client, registered_user, monkeypatch, "original")
    ticket = client.cookies[wechat.PAYMENT_COOKIE]
    assert (await change()).status_code == 200
    assert not (await client.get(STATUS, headers=headers)).json()["change_verified"]
    client.cookies.set(wechat.PAYMENT_COOKIE, ticket, path=wechat.PAYMENT_COOKIE_PATH)
    assert (await change()).status_code == 403
    old = await client.post("/withdrawals", headers=headers, json=WITHDRAWAL)
    assert old.json()["detail"]["code"] == "payment_password_invalid"

    unbind = "/auth/wechat/unbind"
    data = {"current_password": SETUP["current_password"]}
    assert (await client.post(unbind, headers=headers, json=data)).status_code == 400
    data["payment_password"] = "091823"
    assert (await client.post(unbind, headers=headers, json=data)).status_code == 200


@pytest.mark.usefixtures("wechat_enabled")
async def test_login_reset_does_not_grant_payment_change(
    client,
    registered_user,
    admin_user,
    db_session,
):
    user_id = registered_user["user"]["id"]
    await setup_test_payment_password(client, registered_user)
    await _create_binding(db_session, user_id, "original")
    resp = await client.post(
        f"/admin/users/{user_id}/reset-password",
        headers=auth_header(admin_user),
        json={"password": "NewLogin123"},
    )
    assert resp.status_code == 200
    login = await client.post(
        "/auth/login", json={"email": registered_user["user"]["email"], "password": "NewLogin123"}
    )
    await _create_binding(db_session, user_id, "other")
    headers = auth_header(login.json())
    status = (await client.get(STATUS, headers=headers)).json()
    assert status["change_blocked"] and status["state"] == "set"
    assert (await client.post(AUTHORIZE, headers=headers)).status_code == 403
