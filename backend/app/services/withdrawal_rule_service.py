"""提现机会刷新规则（单行读取，缺失时按默认规则创建）。"""

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.withdrawal_rule import WithdrawalRefreshMode, WithdrawalRuleSetting

__all__ = [
    "DEFAULT_INTERVAL_HOURS",
    "DEFAULT_MODE",
    "get_or_create_withdrawal_rule_setting",
]

# 默认规则：模式 A，每隔 24 小时刷新一次。
DEFAULT_MODE = WithdrawalRefreshMode.INTERVAL
DEFAULT_INTERVAL_HOURS = 24


async def get_or_create_withdrawal_rule_setting(
    db: AsyncSession, *, lock: bool = False
) -> WithdrawalRuleSetting:
    """额度与密码状态在首次打开钱包时会并发读取同一行。"""
    statement = select(WithdrawalRuleSetting).where(WithdrawalRuleSetting.id == 1)
    # 先用非锁定读判断是否存在，空表加共享间隙锁再插入会引入死锁。
    setting = await db.scalar(statement)
    if setting is None:
        # ON DUPLICATE 不覆盖管理员已保存的配置。锁定读可见其他事务刚提交的行。
        await db.execute(insert(WithdrawalRuleSetting).values(id=1).on_duplicate_key_update(id=1))
    if setting is None or lock:
        result = await db.execute(
            statement.with_for_update(read=True).execution_options(populate_existing=True)
        )
        return result.scalar_one()
    return setting
