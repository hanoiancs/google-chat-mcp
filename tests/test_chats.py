import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

from google.apps import chat_v1

from models import MemberModel


auth = types.ModuleType("auth")
auth.google_chat_client = Mock()
db = types.ModuleType("db")
db.fetch_people = Mock()
with patch.dict(sys.modules, {"auth": auth, "db": db}):
    import server


class GetChatsTests(unittest.IsolatedAsyncioTestCase):
    async def test_lists_both_chat_types(self):
        chats = [
            chat_v1.Space(
                name="spaces/group",
                display_name="Group",
                space_type=chat_v1.Space.SpaceType.GROUP_CHAT,
            ),
            chat_v1.Space(
                name="spaces/direct",
                space_type=chat_v1.Space.SpaceType.DIRECT_MESSAGE,
            ),
        ]
        with patch.object(server.google_chat_client, "list_spaces", return_value=iter(chats)) as list_spaces:
            result = await server.get_chats(include_members=False)

        self.assertEqual(
            list_spaces.call_args.args[0].filter,
            'space_type = "GROUP_CHAT" OR space_type = "DIRECT_MESSAGE"',
        )
        self.assertEqual(
            [chat.model_dump() for chat in result["spaces"]],
            [
                {"name": "spaces/group", "display_name": "Group", "space_type": "GROUP_CHAT", "members": None},
                {"name": "spaces/direct", "display_name": "", "space_type": "DIRECT_MESSAGE", "members": None},
            ],
        )

    async def test_includes_members_by_default(self):
        chats = [
            chat_v1.Space(name="spaces/group", space_type=chat_v1.Space.SpaceType.GROUP_CHAT),
            chat_v1.Space(name="spaces/direct", space_type=chat_v1.Space.SpaceType.DIRECT_MESSAGE),
        ]
        member = MemberModel(id="123", name="spaces/direct/members/123", display_name="Alice")
        get_members = AsyncMock(side_effect=[{"members": []}, {"members": [member]}])
        with patch.object(server.google_chat_client, "list_spaces", return_value=iter(chats)), \
                patch.object(server, "get_members", get_members):
            result = await server.get_chats()

        self.assertEqual(get_members.await_args_list, [call("spaces/group"), call("spaces/direct")])
        self.assertEqual(result["spaces"][0].members, [])
        self.assertEqual(result["spaces"][1].members, [member])

    async def test_skipping_members_makes_no_membership_calls(self):
        chat = chat_v1.Space(name="spaces/direct", space_type=chat_v1.Space.SpaceType.DIRECT_MESSAGE)
        with patch.object(server.google_chat_client, "list_spaces", return_value=iter([chat])), \
                patch.object(server, "get_members", new_callable=AsyncMock) as get_members:
            result = await server.get_chats(include_members=False)
        get_members.assert_not_awaited()
        self.assertIsNone(result["spaces"][0].members)

    async def test_membership_error_propagates(self):
        chat = chat_v1.Space(name="spaces/direct", space_type=chat_v1.Space.SpaceType.DIRECT_MESSAGE)
        with patch.object(server.google_chat_client, "list_spaces", return_value=iter([chat])), \
                patch.object(server, "get_members", new_callable=AsyncMock, side_effect=RuntimeError("membership failed")):
            with self.assertRaisesRegex(RuntimeError, "membership failed"):
                await server.get_chats()

    async def test_empty_result(self):
        with patch.object(server.google_chat_client, "list_spaces", return_value=iter([])):
            self.assertEqual(await server.get_chats(), {"spaces": []})
