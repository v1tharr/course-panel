import httpx
import pytest

from app.moodle.rest import MoodleRestClient


@pytest.mark.asyncio
async def test_site_info_posts_form_with_async_client():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"sitename": "S", "userid": 5, "username": "u", "fullname": "U N", "functions": [{"name": "core_message_get_conversations"}]})

    c = MoodleRestClient("https://m.example", "tok")
    await c._client.aclose()
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    info = await c.site_info()
    assert info.user_id == 5 and info.functions == ["core_message_get_conversations"]
    assert "wsfunction=core_webservice_get_site_info" in seen["body"]
    await c.aclose()


@pytest.mark.asyncio
async def test_send_message_nested_form_fields():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        return httpx.Response(200, json=[{"id": 9}])

    c = MoodleRestClient("https://m.example", "tok", user_id=1)
    await c._client.aclose()
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert await c.send_message(3, "привет") == 9
    assert "messages%5B0%5D%5Btext%5D" in seen["body"]
    await c.aclose()
