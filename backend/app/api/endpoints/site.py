"""Public site settings endpoints."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DatabaseSession
from app.core.config import settings
from app.models.booster_tag import BoosterTag
from app.models.site_setting import SiteSetting
from app.schemas.booster_tag import BoosterTagListResponse, BoosterTagPublicItem
from app.schemas.site_setting import SiteSettingResponse
from app.services.site_setting_service import get_or_create_site_setting

router = APIRouter(prefix="/site", tags=["site"])

__all__ = ["router", "get_or_create_site_setting"]


@router.get("/settings", response_model=SiteSettingResponse, summary="获取站点设置")
async def get_site_settings(db: DatabaseSession) -> SiteSettingResponse:
    """Return public branding settings, creating the default row on first access."""
    setting = await get_or_create_site_setting(db)
    # human_verify_configured 不是数据库列，按当前服务器 env 回填：
    # 后台据此提示「第三方档需要服务器配置密钥」，前台无需关心。
    response = SiteSettingResponse.model_validate(setting)
    response.human_verify_configured = settings.human_verify_configured
    return response


@router.get(
    "/booster-tags",
    response_model=BoosterTagListResponse,
    summary="获取启用中的打手标签",
)
async def get_booster_tags(db: DatabaseSession) -> BoosterTagListResponse:
    """公开列表：只返回启用标签，按 sort_order、id 升序。"""
    result = await db.execute(
        select(BoosterTag)
        .where(BoosterTag.is_active.is_(True))
        .order_by(BoosterTag.sort_order.asc(), BoosterTag.id.asc())
    )
    return BoosterTagListResponse(
        items=[BoosterTagPublicItem.model_validate(tag) for tag in result.scalars().all()]
    )
