"""售后测试使用与网页一致的上传流程。"""

from io import BytesIO

from httpx import AsyncClient
from PIL import Image

from tests.conftest import auth_header


async def upload_proof(client: AsyncClient, owner: dict, order_id: int) -> str:
    data = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(data, format="PNG")
    response = await client.post(
        f"/orders/{order_id}/after-sale-images",
        files={"image": ("proof.png", data.getvalue(), "image/png")},
        headers=auth_header(owner),
    )
    assert response.status_code == 201, response.text
    return response.json()["url"]
