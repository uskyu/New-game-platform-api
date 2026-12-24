"""后台即时开关必须与手续费设置隔离，并保留完整审计历史。"""

from sqlalchemy import select

from app.models.feature_audit import FeatureAudit
from app.models.withdrawal_rule import WithdrawalRuleSetting
from tests.conftest import auth_header

PATH = "/admin/withdrawal-rule/payment-policy"


async def test_admin_payment_policy(client, admin_user, registered_user, db_session):
    admin = auth_header(admin_user)
    customer = auth_header(registered_user)
    defaults = {
        "payment_password_enabled": True,
        "wechat_payment_change_enabled": True,
        "admin_payment_reset_enabled": True,
    }
    assert (await client.get(PATH, headers=admin)).json() == defaults
    assert (await client.get(PATH, headers=customer)).status_code == 403
    off = {"key": "payment_password_enabled", "enabled": False}
    assert (await client.patch(PATH, json=off, headers=customer)).status_code == 403
    for invalid in [dict(off, enabled="0"), dict(off, key="withdrawal_fee_rate"), dict(off, id=1)]:
        assert (await client.patch(PATH, json=invalid, headers=admin)).status_code == 422

    expected = defaults.copy()
    for key in defaults:
        expected[key] = False
        change = {"key": key, "enabled": False}
        for _ in range(2):
            assert (await client.patch(PATH, json=change, headers=admin)).json() == expected
    # 旧版规则表单提交不会覆盖支付开关。
    result = await client.put(
        "/admin/withdrawal-rule/settings",
        json={"mode": "INTERVAL", "interval_hours": 12, "withdrawal_fee_rate": 3},
        headers=admin,
    )
    assert result.status_code == 200
    status = await client.get("/wallet/payment-password", headers=customer)
    assert status.json()["enabled"] is False
    expected["payment_password_enabled"] = True
    assert (await client.patch(PATH, json=dict(off, enabled=True), headers=admin)).json() == expected
    rule = await db_session.get(WithdrawalRuleSetting, 1)
    assert (rule.interval_hours, rule.withdrawal_fee_rate, rule.payment_policy_version) == (12, 3, 3)
    audit = (await db_session.scalars(select(FeatureAudit).order_by(FeatureAudit.id))).all()
    assert [(row.feature, row.previous_value, row.new_value) for row in audit] == [
        *((key, True, False) for key in defaults),
        ("payment_password_enabled", False, True),
    ]
    assert all(row.admin_id == admin_user["user"]["id"] for row in audit)


async def test_first_wallet_requests_share_defaults(client, registered_user):
    import asyncio

    headers = auth_header(registered_user)
    results = await asyncio.gather(
        client.get("/withdrawals/quota", headers=headers),
        client.get("/wallet/payment-password", headers=headers),
    )
    assert [response.status_code for response in results] == [200, 200]
    assert results[1].json()["enabled"] is True
