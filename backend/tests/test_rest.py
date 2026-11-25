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


def _client(handler):
    import httpx
    from app.moodle.rest import MoodleRestClient
    c = MoodleRestClient("https://m.example", "tok", user_id=1)
    return c, httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_list_conversations_uses_integer_type_and_parses():
    from urllib.parse import parse_qs

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"conversations": [
            {"id": 7, "name": "Анна", "type": 1, "unreadcount": None, "membercount": 2,
             "members": [{"id": 1, "fullname": "Я"}, {"id": 9, "fullname": "Анна"}],
             "messages": [{"id": 3, "useridfrom": 9, "text": "<p>Привет</p>", "timecreated": 100}]}]})

    c, tr = _client(handler)
    await c._client.aclose(); c._client = httpx.AsyncClient(transport=tr)
    items, more = await c.list_conversations()
    assert seen["type"] == ["1"] and seen["userid"] == ["1"]
    assert items[0].name == "Анна" and items[0].last_message == "Привет" and items[0].unread == 0 and not more
    await c.aclose()


@pytest.mark.asyncio
async def test_get_messages_uses_convid_newest_and_member_names():
    from urllib.parse import parse_qs

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"id": 7, "members": [{"id": 9, "fullname": "Анна"}], "messages": [
            {"id": 2, "useridfrom": 1, "text": "ответ", "timecreated": 200},
            {"id": 1, "useridfrom": 9, "text": "привет", "timecreated": 100}]})

    c, tr = _client(handler)
    await c._client.aclose(); c._client = httpx.AsyncClient(transport=tr)
    msgs, more = await c.get_messages(7, limit=30)
    assert seen["convid"] == ["7"] and seen["newest"] == ["1"] and seen["currentuserid"] == ["1"]
    assert "conversationid" not in seen and "newestfirst" not in seen
    assert [m.text for m in msgs] == ["привет", "ответ"]      # от старых к новым
    assert msgs[0].sender_name == "Анна" and msgs[1].mine and not more
    await c.aclose()


@pytest.mark.asyncio
async def test_private_conversation_name_comes_from_other_member():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"conversations": [
            {"id": 1, "name": None, "type": 1, "membercount": 2, "unreadcount": 0,
             "members": [{"id": 9, "fullname": "Иванова Анна Сергеевна"}], "messages": []},
            {"id": 2, "name": "", "type": 1, "membercount": 2, "unreadcount": 0,
             "members": [{"id": 1, "fullname": "Я Сам"}, {"id": 8, "fullname": "Петров Пётр"}], "messages": []},
            {"id": 3, "name": "Группа 101", "type": 2, "membercount": 12, "unreadcount": 0,
             "members": [], "messages": []}]})

    c, tr = _client(handler)
    await c._client.aclose(); c._client = httpx.AsyncClient(transport=tr)
    items, _ = await c.list_conversations()
    assert [i.name for i in items] == ["Иванова Анна Сергеевна", "Петров Пётр", "Группа 101"]
    assert [i.is_group for i in items] == [False, False, True]
    await c.aclose()
