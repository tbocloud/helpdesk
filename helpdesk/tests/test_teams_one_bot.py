# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Phase 38: the TBO Copilot bot carries every Teams notification. It keeps the channels of
the teams it is added to (HDS Teams Channel), posts there, stays quiet in channels, and every
Teams sender uses only it (release B removed Workflows: someone it can't reach gets an email when
allowed, a channel it can't post in gets nothing); infrastructure lines go only to the
infrastructure channel. Settings → Chat & Teams lists who the bot can't reach and sends a test of
each kind. Bot Framework is faked: nothing reaches Microsoft."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import chat_notifications, error_alerts, intake, repairs, standup
from helpdesk.api import chat_settings
from helpdesk.copilot import assistant, people, teams
from helpdesk.test_utils import (
    call_as_user,
    create_agent,
    enable_chat_notifications,
    hold_commits,
    make_copilot_settings,
    make_department,
    make_tasky_user,
    set_standup_settings,
)

SERVICE = "https://smba.trafficmanager.net/emea/"
BOT = "28:bot-app-id"
TEAM = "19:team-ops@thread.tacv2"
INFRA = "19:infra@thread.tacv2"
DEPLOYS = "19:deploys@thread.tacv2"
# plain HTTP from chat_notifications is Slack's only: on Teams nothing goes that way
HTTP_POST = "helpdesk.chat_notifications.requests.post"
MANAGER = ("manager.bot@one-bot.example", "Bot Manager")
AGENT = ("agent.bot@one-bot.example", "Bot Agent")
API = "helpdesk.api.chat_settings."


class BotCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(
            frappe.clear_document_cache, "HD Chat Settings", "HD Chat Settings"
        )
        make_copilot_settings(
            enabled=1,
            teams_bot_enabled=1,
            teams_bot_app_id="bot-app-id",
            teams_bot_secret="s3cret",
            teams_tenant_id="tenant-1",
        )
        self.calls = []
        self.listed = [{"id": TEAM, "name": None}, {"id": INFRA, "name": "Infra"}]
        self.fail_posts = False
        patcher = patch.object(teams, "call", side_effect=self.fake_call)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch(HTTP_POST, return_value=MagicMock(status_code=202))
        self.http_post = patcher.start()
        self.addCleanup(patcher.stop)

    def fake_call(self, method, service_url, path, body=None):
        if method == "POST" and self.fail_posts:
            raise teams.TeamsError("Bot Framework POST: 403")
        self.calls.append((method, service_url, path, body))
        if method == "GET" and path.endswith("/conversations"):
            if self.listed is None:
                raise teams.TeamsError("Bot Framework GET: 403")
            return {"conversations": self.listed}
        if method == "GET" and "/members/" in path:
            return {"email": "someone@one-bot.example"}
        return {"id": f"act-{len(self.calls)}"}

    def posted(self) -> list:
        return [c for c in self.calls if c[0] == "POST"]

    def update(self, channel_data: dict | None = None, **extra) -> dict:
        """A conversationUpdate from the team."""
        return {
            "type": "conversationUpdate",
            "serviceUrl": SERVICE,
            "channelData": {
                "tenant": {"id": "tenant-1"},
                "team": {"id": TEAM, "name": "Ops"},
                **(channel_data or {}),
            },
            "recipient": {"id": BOT},
            "from": {"id": "29:admin", "aadObjectId": "aad-teams-admin"},
            "conversation": {"id": TEAM, "conversationType": "channel"},
            **extra,
        }

    def add_bot(self):
        teams.handle_activity(
            self.update({"eventType": "teamMemberAdded"}, membersAdded=[{"id": BOT}])
        )

    def channel(self, channel_id: str):
        return frappe.get_doc(teams.CHANNEL, {"channel_id": channel_id})

    def posts_to(self, conversation: str) -> list[dict]:
        """The bodies the bot posted in a conversation."""
        return [
            body
            for method, _url, path, body in self.calls
            if method == "POST"
            and path == f"/v3/conversations/{conversation}/activities"
        ]


def text_of(body: dict) -> str:
    """The first line of a Bot Framework activity."""
    if body.get("text"):
        return body["text"]
    return body["attachments"][0]["content"]["body"][0]["text"]


class TestTheBotRemembersChannels(BotCase):
    def test_a_team_install_keeps_every_channel_then_follows_its_changes(self):
        self.add_bot()
        general, infra = self.channel(TEAM), self.channel(INFRA)
        self.assertEqual((general.title, infra.title), ("Ops › General", "Ops › Infra"))
        self.assertEqual(
            (infra.active, infra.team_id, infra.service_url, infra.tenant_id),
            (1, TEAM, SERVICE, "tenant-1"),
        )
        # a team install is not a person's chat: nobody is remembered from it
        self.assertFalse(
            frappe.db.exists(teams.TEAMS_USER, {"aad_object_id": "aad-teams-admin"})
        )

        teams.handle_activity(
            self.update(
                {
                    "eventType": "channelRenamed",
                    "team": {"id": TEAM},
                    "channel": {"id": INFRA, "name": "Infra alerts"},
                }
            )
        )
        self.assertEqual(self.channel(INFRA).title, "Ops › Infra alerts")
        teams.handle_activity(
            self.update(
                {
                    "eventType": "channelCreated",
                    "team": {"id": TEAM},
                    "channel": {"id": DEPLOYS, "name": "Deploys"},
                }
            )
        )
        self.assertEqual(self.channel(DEPLOYS).title, "Ops › Deploys")
        teams.handle_activity(
            self.update(
                {
                    "eventType": "channelDeleted",
                    "team": {"id": TEAM},
                    "channel": {"id": DEPLOYS, "name": "Deploys"},
                }
            )
        )
        self.assertEqual(self.channel(DEPLOYS).active, 0)
        teams.handle_activity(
            self.update(
                {"eventType": "teamRenamed", "team": {"id": TEAM, "name": "Operations"}}
            )
        )
        self.assertEqual(self.channel(TEAM).title, "Operations › General")
        self.assertEqual(self.channel(INFRA).title, "Operations › Infra alerts")

        teams.handle_activity(
            self.update(
                {"eventType": "teamMemberRemoved"}, membersRemoved=[{"id": BOT}]
            )
        )
        self.assertEqual({self.channel(c).active for c in (TEAM, INFRA, DEPLOYS)}, {0})
        # added again: the channels still there come back, the others stay off
        self.listed = [{"id": TEAM, "name": None}]
        self.add_bot()
        self.assertEqual(
            (self.channel(TEAM).active, self.channel(INFRA).active), (1, 0)
        )

    def test_someone_else_joining_the_team_changes_nothing(self):
        teams.handle_activity(
            self.update(
                {"eventType": "teamMemberAdded"}, membersAdded=[{"id": "29:someone"}]
            )
        )
        self.assertFalse(frappe.db.exists(teams.CHANNEL, {"team_id": TEAM}))

    def test_a_personal_install_still_keeps_the_persons_chat(self):
        teams.handle_activity(
            {
                "type": "conversationUpdate",
                "serviceUrl": SERVICE,
                "channelData": {"tenant": {"id": "tenant-1"}},
                "recipient": {"id": BOT},
                "from": {"id": "29:person", "aadObjectId": "aad-one-bot-person"},
                "membersAdded": [{"id": BOT}],
                "conversation": {"id": "a:personal-1", "conversationType": "personal"},
            }
        )
        person = frappe.get_doc(
            teams.TEAMS_USER, {"aad_object_id": "aad-one-bot-person"}
        )
        self.assertEqual(person.conversation_id, "a:personal-1")
        self.assertFalse(frappe.db.exists(teams.CHANNEL, {"service_url": SERVICE}))

    def test_when_bot_framework_wont_list_them_the_general_channel_is_kept(self):
        self.listed = None
        with patch.object(teams.frappe, "log_error") as logged:
            self.add_bot()
        logged.assert_called_once()
        self.assertEqual(self.channel(TEAM).title, "Ops › General")
        self.assertFalse(frappe.db.exists(teams.CHANNEL, {"channel_id": INFRA}))


class TestTheBotPostsInChannels(BotCase):
    def test_a_post_is_a_new_message_in_the_channel(self):
        self.add_bot()
        reply = assistant.card("", ["Disk almost full"], links=[("Open", "https://x")])
        sent = teams.post_to_channel(self.channel(INFRA).name, reply)
        (body,) = self.posts_to(INFRA)
        self.assertEqual(sent, f"act-{len(self.calls)}")
        self.assertEqual(self.calls[-1][1], SERVICE)
        self.assertEqual(text_of(body), "Disk almost full")
        self.assertNotIn("replyToId", body)  # a new post, not a reply

    def test_nothing_is_posted_where_the_bot_left_or_when_it_is_off(self):
        self.add_bot()
        infra = self.channel(INFRA)
        infra.db_set("active", 0)
        self.assertIsNone(teams.post_to_channel(infra.name, assistant.text_card("x")))
        infra.db_set("active", 1)
        make_copilot_settings(teams_bot_enabled=0)
        self.assertIsNone(teams.post_to_channel(infra.name, assistant.text_card("x")))
        self.assertEqual(self.posts_to(INFRA), [])


class TestTheBotStaysQuietInChannels(BotCase):
    def test_a_message_in_a_channel_or_group_chat_gets_one_line_and_no_answer(self):
        for kind, conversation in (
            ("channel", f"{INFRA};messageid=1700"),
            ("groupChat", "19:group@thread.v2"),
        ):
            with patch.object(assistant, "receive") as receive, patch.object(
                teams.frappe, "enqueue"
            ) as queued:
                teams.handle_activity(
                    {
                        "type": "message",
                        "id": "m9",
                        "text": "<at>TBO Copilot</at> what is waiting for me",
                        "serviceUrl": SERVICE,
                        "channelData": {"tenant": {"id": "tenant-1"}},
                        "from": {"id": "29:dev", "aadObjectId": "aad-one-bot-dev"},
                        "recipient": {"id": BOT},
                        "conversation": {"id": conversation, "conversationType": kind},
                    }
                )
            receive.assert_not_called()
            queued.assert_not_called()
            (body,) = self.posts_to(conversation)
            self.assertIn("personal chat", text_of(body))
            self.assertEqual(body["replyToId"], "m9")
        self.assertFalse(
            frappe.db.exists(teams.TEAMS_USER, {"aad_object_id": "aad-one-bot-dev"})
        )

    def test_a_cards_button_pressed_in_a_channel_does_nothing(self):
        with patch.object(assistant, "press") as press:
            answer = teams.handle_activity(
                {
                    "type": "invoke",
                    "name": "adaptiveCard/action",
                    "id": "i1",
                    "serviceUrl": SERVICE,
                    "channelData": {"tenant": {"id": "tenant-1"}},
                    "from": {"id": "29:dev", "aadObjectId": "aad-one-bot-dev"},
                    "recipient": {"id": BOT},
                    "conversation": {
                        "id": f"{INFRA};messageid=1700",
                        "conversationType": "channel",
                    },
                    "value": {"action": {"verb": "approve", "data": {"approval": "x"}}},
                }
            )
        press.assert_not_called()
        self.assertEqual((answer["statusCode"], answer["type"]), (200, teams.CARD))
        self.assertIn("personal chat", answer["value"]["body"][0]["text"])
        self.assertFalse(
            frappe.db.exists(teams.TEAMS_USER, {"aad_object_id": "aad-one-bot-dev"})
        )

    def test_the_app_can_be_added_to_a_team_and_answers_only_in_a_personal_chat(self):
        bot = teams.manifest()["bots"][0]
        self.assertEqual(bot["scopes"], ["personal", "team"])
        self.assertEqual(
            [scope for commands in bot["commandLists"] for scope in commands["scopes"]],
            ["personal"],
        )

    def test_a_team_scoped_app_declares_its_channel_support(self):
        # the Teams admin centre refuses a team-scoped app without supportsChannelFeatures, which
        # exists from manifest 1.25 on (1.0.7 was refused, 4 Dec 2026)
        manifest = teams.manifest()
        self.assertEqual(manifest["manifestVersion"], "1.25")
        self.assertEqual(
            manifest["$schema"],
            "https://developer.microsoft.com/en-us/json-schemas/teams/v1.25/MicrosoftTeams.schema.json",
        )
        self.assertEqual(manifest["supportsChannelFeatures"], "tier1")


class SendersCase(BotCase):
    def setUp(self):
        super().setUp()
        self.add_bot()
        self.general = self.channel(TEAM).name
        self.infra = self.channel(INFRA).name

    def chat(self, **values):
        enable_chat_notifications("Microsoft Teams", **values)


class TestTheSendersUseTheBot(SendersCase):
    def test_escalations_go_by_the_bot_in_its_channel(self):
        self.chat(teams_bot_channel=self.general)
        chat_notifications.deliver_escalation("Copilot needs a person", "/tickets/7")
        (body,) = self.posts_to(TEAM)
        self.assertEqual(
            body["attachments"][0]["content"]["body"][0]["text"],
            "Copilot needs a person",
        )
        self.http_post.assert_not_called()

    def test_without_the_bots_escalation_channel_nothing_is_posted(self):
        self.chat()  # no bot channel picked
        self.assertIsNone(chat_notifications.channel_route("Escalated"))
        chat_notifications.deliver_escalation("Copilot needs a person", "/tickets/7")
        self.chat(teams_bot_channel=self.general)
        self.channel(TEAM).db_set("active", 0)  # the bot left the channel
        self.assertIsNone(chat_notifications.channel_route("Escalated"))
        self.channel(TEAM).db_set("active", 1)
        self.fail_posts = True  # Bot Framework refuses the post
        with patch.object(chat_notifications.frappe, "log_error") as logged:
            route = chat_notifications.channel_route("Escalated")
        self.assertIsNone(route)
        self.assertEqual(
            logged.call_args.kwargs["title"], chat_notifications.BOT_CHANNEL_ERROR
        )
        self.assertEqual(self.posted(), [])
        self.http_post.assert_not_called()
        # and it is left out of the error digest, as other delivery errors are
        self.assertIn(
            chat_notifications.BOT_CHANNEL_ERROR, error_alerts.CHAT_ERROR_TITLES
        )

    def test_the_error_digest_goes_by_the_bot(self):
        self.chat(teams_bot_channel=self.general, post_error_alerts=1)
        # the Error Log itself isn't written: on v16 its rows outlive the test's rollback
        with patch.object(
            error_alerts,
            "new_error_counts",
            return_value=[("One bot digest test error", 2)],
        ):
            error_alerts.post_error_digest()
        (body,) = self.posts_to(TEAM)
        # each error its own line under the heading (the owner, 9 Dec 2026: easy to read)
        self.assertEqual(
            [b["text"] for b in body["attachments"][0]["content"]["body"]][1:],
            ["• 2 × One bot digest test error"],
        )
        self.http_post.assert_not_called()

    def test_stand_up_summaries_go_to_the_departments_bot_channel_first(self):
        self.chat(teams_bot_channel=self.general)
        path = "/standup?team=Delivery"
        self.assertEqual(
            standup.post_summary("Stand-up · Delivery", path, self.infra),
            chat_notifications.BOT,
        )
        self.assertEqual(
            [text_of(body) for body in self.posts_to(INFRA)], ["Stand-up · Delivery"]
        )
        self.assertEqual(self.posts_to(TEAM), [])
        self.http_post.assert_not_called()

    def test_a_department_without_a_bot_channel_goes_to_the_escalation_channel(self):
        self.chat(teams_bot_channel=self.general)
        path = "/standup?team=Sales"
        self.assertEqual(
            standup.post_summary("Stand-up · Sales", path), chat_notifications.BOT
        )
        # the bot left the department's channel: the escalation channel too
        self.channel(INFRA).db_set("active", 0)
        self.assertEqual(
            standup.post_summary("Stand-up · Delivery", path, self.infra),
            chat_notifications.BOT,
        )
        self.assertEqual(
            [text_of(body) for body in self.posts_to(TEAM)],
            ["Stand-up · Sales", "Stand-up · Delivery"],
        )
        self.assertEqual(self.posts_to(INFRA), [])
        # no escalation channel either: not posted
        self.chat()
        self.assertIsNone(standup.post_summary("Stand-up · Sales", path))
        self.assertEqual(len(self.posted()), 2)
        self.http_post.assert_not_called()

    def test_alert_notices_and_repair_lines_go_only_to_the_infrastructure_channel(self):
        # no infrastructure channel: nothing is posted, not even to the escalation channel
        self.chat(teams_bot_channel=self.general)
        self.assertIsNone(intake.post_to_channel("Alert opened: disk full", "7"))
        self.assertIsNone(repairs.post_now("🔧 Fixed by Copilot: disk"))
        self.assertEqual(self.posted(), [])
        self.http_post.assert_not_called()

        self.chat(teams_bot_channel=self.general, teams_infra_channel=self.infra)
        self.assertEqual(
            intake.post_to_channel("Alert opened: disk full", "7"),
            chat_notifications.BOT,
        )
        self.assertEqual(
            repairs.post_now("🔧 Fixed by Copilot: disk", "/tickets/7"),
            chat_notifications.BOT,
        )
        self.assertEqual(
            [text_of(body) for body in self.posts_to(INFRA)],
            ["Alert opened: disk full", "🔧 Fixed by Copilot: disk"],
        )
        self.assertEqual(self.posts_to(TEAM), [])
        self.http_post.assert_not_called()

    def test_on_slack_alert_notices_keep_the_escalation_channel(self):
        enable_chat_notifications("Slack", slack_escalation_channel="C0123ABCD")
        with patch.object(chat_notifications, "slack_post") as slack:
            route = intake.post_to_channel("Alert opened: disk full", "7")
        self.assertEqual(route, chat_notifications.SLACK_ROUTE)
        self.assertEqual(slack.call_args.args[0], "C0123ABCD")

    def test_the_infrastructure_channel_is_never_the_escalation_channel(self):
        self.chat(teams_bot_channel=self.general)
        doc = frappe.get_doc("HD Chat Settings")
        doc.teams_infra_channel = self.general
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)
        self.channel(INFRA).db_set("active", 0)
        doc.reload()
        doc.teams_infra_channel = self.infra  # the bot left it
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)


class TestInfrastructureNeverEscalates(SendersCase):
    def test_tell_infra_never_posts_to_the_escalation_channel(self):
        self.chat(teams_bot_channel=self.general)
        escalations = frappe.db.count("HD Chat Escalation")
        with patch.object(chat_notifications, "post_escalation") as escalated:
            people.tell_infra("The monitor went quiet")
        escalated.assert_not_called()
        self.assertEqual(frappe.db.count("HD Chat Escalation"), escalations)
        self.assertEqual(self.posts_to(TEAM), [])
        self.http_post.assert_not_called()

    def check_only_the_infrastructure_channel(self, tell, words: str):
        """`tell()` sends infrastructure news: never the escalation channel; with an
        infrastructure channel picked, there."""
        self.chat(teams_bot_channel=self.general)  # no infrastructure channel yet
        with patch.object(chat_notifications, "post_escalation") as escalated:
            tell()
        escalated.assert_not_called()
        self.assertEqual(self.posted(), [])
        self.http_post.assert_not_called()
        self.chat(teams_bot_channel=self.general, teams_infra_channel=self.infra)
        with patch.object(chat_notifications, "post_escalation") as escalated:
            tell()
        escalated.assert_not_called()
        (body,) = self.posts_to(INFRA)
        self.assertIn(words, text_of(body))
        self.assertEqual(self.posts_to(TEAM), [])
        self.http_post.assert_not_called()

    def test_a_quiet_monitor_nobody_is_set_for_reaches_only_the_infrastructure_channel(
        self,
    ):
        from datetime import timedelta

        from helpdesk import monitor
        from helpdesk.copilot import approvals

        keys = [
            key.format(source="watcher")
            for key in (
                monitor.HEARTBEAT_KEY,
                monitor.LAST_SEEN_KEY,
                monitor.QUIET_TOLD_KEY,
            )
        ]
        once = frappe.cache.make_key(monitor.QUIET_ONCE_KEY.format(source="watcher"))

        def clear():
            for key in keys:
                frappe.cache.delete_value(key)
            frappe.cache.delete(once)

        clear()
        self.addCleanup(clear)
        now = frappe.utils.now_datetime()

        def quiet():
            frappe.cache.delete(once)  # told once an hour: each check may tell again
            frappe.cache.set_value(keys[1], str(now - timedelta(hours=2)))
            monitor.watch_heartbeats(now)

        # with no Infrastructure person working, the Leaders hear it (Phase 23)
        with patch.object(people, "tell_infra", return_value=[]), patch.object(
            approvals, "leaders", return_value=[]
        ):
            self.check_only_the_infrastructure_channel(quiet, "has been quiet")

    def test_an_infrastructure_action_that_keeps_waiting_reaches_only_its_channel(self):
        from helpdesk.copilot import actions

        approval = frappe._dict(
            assigned_to=None, ticket=None, name="one-bot-action", risk="normal"
        )
        with patch.object(actions, "send_card"), patch.object(
            people, "infra_today", return_value=[]
        ):
            self.check_only_the_infrastructure_channel(
                lambda: actions.announce(
                    approval,
                    "An action has waited 45 minutes for approval: restart a bench",
                    escalate=True,
                ),
                "restart a bench",
            )


class TestWhoTheBotCantReach(SendersCase):
    def person(self, user: str, aad: str, **values):
        frappe.get_doc(
            {
                "doctype": teams.TEAMS_USER,
                "aad_object_id": aad,
                "user": user,
                "email": user,
                **values,
            }
        ).insert(ignore_permissions=True)

    def test_active_agents_without_a_personal_chat_with_the_bot(self):
        reached, never, no_chat, off, gone = (
            create_agent(f"{name}@one-bot.example").name
            for name in ("reached", "never", "nochat", "off", "gone")
        )
        chat = {"service_url": SERVICE, "conversation_id": "a:personal"}
        self.person(reached, "aad-reached", **chat)
        self.person(no_chat, "aad-nochat")  # wrote once in a channel, never in a chat
        self.person(off, "aad-off", disabled=1, **chat)
        frappe.db.set_value("HD Agent", {"user": gone}, "is_active", 0)
        users = {row["user"] for row in chat_settings.unreachable_people()}
        for user in (never, no_chat, off):
            self.assertIn(user, users)
        for user in (reached, gone):
            self.assertNotIn(user, users)

    def test_the_settings_page_lists_them_and_the_channels(self):
        make_tasky_user(*MANAGER, roles=("Agent Manager",))
        make_tasky_user(*AGENT)
        self.chat(teams_bot_channel=self.general)
        result = call_as_user(MANAGER[0], API + "get_settings")
        self.assertTrue(result["bot"]["enabled"])
        self.assertIn(AGENT[0], [row["user"] for row in result["bot"]["unreachable"]])
        options = {row["value"]: row["label"] for row in result["teams_channels"]}
        self.assertEqual(options[self.general], "Ops › General")
        self.assertEqual(result["settings"]["teams_bot_channel"], self.general)
        # the infrastructure channel is picked and saved from the page
        call_as_user(
            MANAGER[0],
            API + "save_settings",
            values={"teams_infra_channel": self.infra},
        )
        self.assertEqual(
            frappe.db.get_single_value("HD Chat Settings", "teams_infra_channel"),
            self.infra,
        )
        for method in ("get_settings", "send_test_of_each_kind"):
            with self.assertRaises(frappe.PermissionError):
                call_as_user(AGENT[0], API + method)


class TestTeamsRefusesAPerson(SendersCase):
    """Teams answers BotDisabledByAdmin (or the app was removed, or the person blocked the bot):
    that person gets no Teams message (an email when allowed), without an Error Log each time,
    and is listed as one the bot can't reach (Arun, 4 Dec 2026)."""

    def setUp(self):
        super().setUp()
        self.chat()
        self.user = create_agent("refused@one-bot.example").name
        self.personal = "a:refused-personal"
        frappe.get_doc(
            {
                "doctype": teams.TEAMS_USER,
                "aad_object_id": "aad-refused",
                "user": self.user,
                "email": self.user,
                "service_url": SERVICE,
                "conversation_id": self.personal,
            }
        ).insert(ignore_permissions=True)
        self.refusal = "BotDisabledByAdmin"

    def fake_call(self, method, service_url, path, body=None):
        if method == "POST" and self.personal in path and self.refusal:
            self.calls.append((method, service_url, path, body))
            raise teams.TeamsError(
                "Bot Framework POST: 403 BotDisabledByAdmin", code=self.refusal
            )
        return super().fake_call(method, service_url, path, body)

    def row(self):
        return frappe.get_doc(teams.TEAMS_USER, {"user": self.user})

    def tries(self) -> int:
        return len([c for c in self.calls if self.personal in c[2]])

    def test_a_refused_person_gets_no_teams_message_and_no_error_is_logged(self):
        with patch.object(chat_notifications.frappe, "log_error") as logged:
            route = chat_notifications.direct_route(self.user, "Your ticket moved")
            self.assertIsNone(route)
            row = self.row()
            self.assertTrue(row.refused_since)
            self.assertEqual(
                row.refused_reason,
                "The Teams admin has blocked the app for this person.",
            )
            # the next message doesn't ask Teams again for a day
            self.assertFalse(teams.reachable(self.user))
            self.assertIsNone(chat_notifications.direct_route(self.user, "And again"))
            self.assertEqual(self.tries(), 1)
        logged.assert_not_called()
        self.http_post.assert_not_called()
        (listed,) = [
            p for p in chat_settings.unreachable_people() if p["user"] == self.user
        ]
        self.assertEqual(
            listed["why"], "The Teams admin has blocked the app for this person."
        )

    def test_each_refusal_teams_gives_counts(self):
        for code, words in (
            ("BotNotInConversationRoster", "The app isn't installed"),
            ("ConversationBlockedByUser", "This person has blocked the bot."),
        ):
            self.row().db_set({"refused_since": None, "refused_reason": None})
            self.refusal = code
            self.assertFalse(
                chat_notifications.send_by_copilot_bot(self.user, "Hi", None)
            )
            self.assertIn(words, self.row().refused_reason)

    def test_the_bot_tries_again_a_day_later_and_when_they_write(self):
        chat_notifications.direct_route(self.user, "Blocked")
        self.row().db_set("refused_since", frappe.utils.add_to_date(None, hours=-25))
        self.assertTrue(teams.reachable(self.user))
        self.refusal = None  # the admin has installed it for them since
        self.assertEqual(
            chat_notifications.direct_route(self.user, "Now it works"),
            chat_notifications.BOT,
        )
        self.assertFalse(self.row().refused_since)
        self.assertNotIn(
            self.user, [p["user"] for p in chat_settings.unreachable_people()]
        )
        # refused again, then they write to the bot in their personal chat
        self.refusal = "BotDisabledByAdmin"
        chat_notifications.direct_route(self.user, "Blocked again")
        self.assertTrue(self.row().refused_since)
        teams.remember(
            {
                "from": {"id": "29:refused", "aadObjectId": "aad-refused"},
                "conversation": {"id": self.personal, "conversationType": "personal"},
                "serviceUrl": SERVICE,
            }
        )
        self.assertFalse(self.row().refused_since)
        self.assertTrue(teams.reachable(self.user))

    def test_a_refused_person_gets_an_email_when_allowed(self):
        from helpdesk.helpdesk.doctype.hd_notification.hd_notification import (
            HDNotification,
        )

        for email_them in (1, 0):
            self.chat(email_when_unreachable=email_them)
            notification = frappe.get_doc(
                {
                    "doctype": "HD Notification",
                    "notification_type": "Reminder",
                    "user_to": self.user,
                    "user_from": self.user,
                    "message": f"Your ticket moved ({email_them})",
                    "link": "/my-work",
                }
            )
            notification.flags.skip_delivery = True
            notification.insert(ignore_permissions=True)
            with patch.object(HDNotification, "send_email") as emailed:
                chat_notifications.deliver_notification(notification.name)
            self.assertEqual(emailed.call_count, email_them)
        self.assertEqual(self.tries(), 1)  # refused once, then left for a day
        self.http_post.assert_not_called()

    def test_other_failures_are_still_errors(self):
        self.refusal = None
        self.fail_posts = True  # a 403 without Bot Framework's code
        with patch.object(chat_notifications.frappe, "log_error") as logged:
            self.assertIsNone(chat_notifications.direct_route(self.user, "Hi"))
        self.assertEqual(
            logged.call_args.kwargs["title"], chat_notifications.BOT_DIRECT_ERROR
        )
        self.assertFalse(self.row().refused_since)
        self.assertTrue(teams.reachable(self.user))

    def test_a_copilot_card_waits_in_the_persons_panel(self):
        reply = assistant.card("A deploy waits for you", ["Approve or reject it"])
        with patch.object(assistant.frappe, "log_error") as logged:
            channel = assistant.send(self.user, reply)
        logged.assert_not_called()
        self.assertEqual(channel, "Web")
        message = frappe.get_last_doc(assistant.MESSAGE, {"user": self.user})
        self.assertEqual(
            frappe.db.get_value(assistant.CHAT, message.chat, "channel"), "Web"
        )
        # the next card goes to the panel at once
        self.assertEqual(assistant.send(self.user, reply), "Web")
        self.assertEqual(self.tries(), 1)


class TestATestOfEachKind(SendersCase):
    def setUp(self):
        super().setUp()
        make_tasky_user(*MANAGER, roles=("Agent Manager",))
        frappe.get_doc(
            {
                "doctype": teams.TEAMS_USER,
                "aad_object_id": "aad-one-bot-manager",
                "user": MANAGER[0],
                "email": MANAGER[0],
                "service_url": SERVICE,
                "conversation_id": "a:personal-manager",
            }
        ).insert(ignore_permissions=True)
        self.with_bot = make_department("One Bot Delivery").name
        self.without_channel = make_department("One Bot Sales").name

    def test_each_kind_goes_its_way_marked_test(self):
        self.chat(teams_bot_channel=self.general, teams_infra_channel=self.infra)
        set_standup_settings(
            departments=[
                {"department": self.with_bot, "bot_channel": self.infra},
                # no channel of its own: its summary goes to the escalation channel, tested
                {"department": self.without_channel},
            ]
        )
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        routes = {row["kind"]: row["route"] for row in result["results"]}
        bot = chat_notifications.BOT
        self.assertEqual(
            routes,
            {
                "Mention": bot,
                "Reminder": bot,
                "New ticket": bot,
                "Task assignment": bot,
                "Stand-up draft": bot,
                "Follow-up digest": bot,
                "Escalation": bot,
                "Error digest": bot,
                f"Stand-up summary: {self.with_bot}": bot,
                "Alert notice": bot,
                "Repair line": bot,
            },
        )
        self.assertTrue(result["ok"])
        self.assertEqual(
            [d["label"] for d in result["details"]], list(routes)
        )  # the page shows each kind with how it went
        self.assertEqual(len(self.posts_to("a:personal-manager")), 6)
        self.assertEqual(len(self.posts_to(TEAM)), 2)
        self.assertEqual(len(self.posts_to(INFRA)), 3)
        texts = [text_of(body) for *_call, body in self.calls if body]
        self.assertEqual(len(texts), 11)
        for text in texts:
            self.assertTrue(text.startswith("Test:"), text)
        self.http_post.assert_not_called()

    def test_a_department_channel_the_bot_left_is_shown_not_hidden(self):
        # a real summary would go to the escalation channel; the test says the channel is dead
        self.chat(teams_bot_channel=self.general, teams_infra_channel=self.infra)
        set_standup_settings(
            departments=[{"department": self.with_bot, "bot_channel": self.infra}]
        )
        self.channel(INFRA).db_set("active", 0)  # the bot left the channel
        self.addCleanup(self.channel(INFRA).db_set, "active", 1)
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        rows = {row["kind"]: row for row in result["results"]}
        summary = rows[f"Stand-up summary: {self.with_bot}"]
        self.assertEqual(summary["route"], "")
        self.assertIn("no longer in its channel", summary["outcome"])
        self.assertIn("escalation channel until then", summary["outcome"])
        self.assertEqual(rows["Escalation"]["route"], chat_notifications.BOT)
        self.assertFalse(result["ok"])
        self.assertEqual(len(self.posts_to(TEAM)), 2)  # escalation + error digest only
        self.assertEqual(self.posts_to(INFRA), [])

    def test_without_an_escalation_channel_a_dead_department_channel_says_nothing_goes(
        self,
    ):
        # CodeRabbit, PR #423: no escalation channel, so its summaries are not posted anywhere
        self.chat(teams_infra_channel=self.infra)
        set_standup_settings(
            departments=[{"department": self.with_bot, "bot_channel": self.infra}]
        )
        self.channel(INFRA).db_set("active", 0)  # the bot left the channel
        self.addCleanup(self.channel(INFRA).db_set, "active", 1)
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        rows = {row["kind"]: row for row in result["results"]}
        summary = rows[f"Stand-up summary: {self.with_bot}"]
        self.assertIn("no longer in its channel", summary["outcome"])
        self.assertIn("not posted until then", summary["outcome"])
        self.assertNotIn("go to the escalation channel", summary["outcome"])

    def test_no_department_channel_and_no_escalation_channel_says_nothing_goes(self):
        set_standup_settings(departments=[])
        self.chat()
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        outcomes = {row["kind"]: row["outcome"] for row in result["results"]}
        self.assertIn("summaries are not posted", outcomes["Stand-up summary"])
        self.chat(teams_bot_channel=self.general)
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        outcomes = {row["kind"]: row["outcome"] for row in result["results"]}
        self.assertIn(
            "their summaries go to the escalation channel", outcomes["Stand-up summary"]
        )

    def test_the_desk_test_says_why_a_picked_escalation_channel_got_nothing(self):
        # CodeRabbit, PR #423: a picked channel is never called missing
        self.chat()
        self.assertIn(
            "has no escalation channel", chat_notifications.nothing_sent_message()
        )
        self.chat(teams_bot_channel=self.general)
        said = chat_notifications.nothing_sent_message()
        self.assertIn("its post in the escalation channel failed", said)
        self.assertNotIn("has no escalation channel", said)
        self.channel(TEAM).db_set("active", 0)  # the bot left the channel
        self.addCleanup(self.channel(TEAM).db_set, "active", 1)
        said = chat_notifications.nothing_sent_message()
        self.assertIn("no longer in its escalation channel", said)
        make_copilot_settings(teams_bot_enabled=0)
        self.assertIn(
            "the TBO Copilot bot is off", chat_notifications.nothing_sent_message()
        )

    def test_a_picked_channel_the_bot_cant_post_in_is_not_called_missing(self):
        self.chat(teams_bot_channel=self.general)
        make_copilot_settings(teams_bot_enabled=0)
        said = chat_settings.not_sent_message("channel")
        self.assertIn("couldn't post in the escalation channel", said)
        self.chat(teams_bot_channel=None)
        self.assertIn(
            "No escalation channel yet", chat_settings.not_sent_message("channel")
        )

    def test_the_email_promise_follows_the_setting(self):
        self.chat(email_when_unreachable=1)
        self.assertIn(
            "get their reminders by email", chat_notifications.direct_not_sent_message()
        )
        self.chat(email_when_unreachable=0)
        said = chat_notifications.direct_not_sent_message()
        self.assertIn("no reminder in chat or by email", said)
        self.assertNotIn("get their reminders by email", said)

    def test_nothing_set_up_says_why_for_each(self):
        make_copilot_settings(teams_bot_enabled=0)
        self.chat(email_when_unreachable=0)
        set_standup_settings(departments=[])
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        self.assertFalse(result["ok"])
        self.assertEqual({row["route"] for row in result["results"]}, {""})
        outcomes = {row["kind"]: row["outcome"] for row in result["results"]}
        self.assertIn("the TBO Copilot bot is off", outcomes["Mention"])
        self.assertIn("no escalation channel", outcomes["Escalation"])
        self.assertIn("no department has its own channel", outcomes["Stand-up summary"])
        self.assertIn("no infrastructure channel", outcomes["Alert notice"])
        self.assertEqual(self.posted(), [])
        self.http_post.assert_not_called()

    def test_with_the_bot_on_a_person_without_its_chat_is_told_why(self):
        self.chat(email_when_unreachable=0)
        frappe.db.delete(teams.TEAMS_USER, {"user": MANAGER[0]})
        row = chat_settings.direct_test(
            "Reminder", MANAGER[0], "Test: x", "/my-work", MagicMock()
        )
        self.assertEqual(row["route"], "")
        self.assertIn("no personal chat with you", row["outcome"])
        self.assertEqual(self.posted(), [])

    def test_a_kind_chat_cant_carry_goes_by_email_when_allowed(self):
        make_copilot_settings(teams_bot_enabled=0)
        self.chat(email_when_unreachable=1)
        send_email = MagicMock()
        with patch.object(chat_settings, "queued_emails", side_effect=[0, 1]):
            row = chat_settings.direct_test(
                "Reminder", MANAGER[0], "Test: x", "/my-work", send_email
            )
        send_email.assert_called_once()
        self.assertEqual(row["route"], chat_notifications.EMAIL)
        with patch.object(chat_settings, "queued_emails", side_effect=[0, 0]):
            row = chat_settings.direct_test(
                "Task assignment", MANAGER[0], "Test: x", "/my-work", MagicMock()
            )
        self.assertEqual(row["route"], "")
        self.assertIn("no email either", row["outcome"])

    def test_with_chat_off_it_says_real_notifications_go_by_email(self):
        self.chat(enabled=0, teams_bot_channel=self.general)
        result = call_as_user(MANAGER[0], API + "send_test_of_each_kind")
        self.assertIn("Chat is off", result["message"])


class TestTheStandUpPagePicksTheBotChannel(SendersCase):
    def test_each_department_picks_one_of_the_bots_channels(self):
        make_tasky_user(*MANAGER, roles=("Agent Manager",))
        self.chat()
        department = make_department("One Bot Delivery").name
        save = "helpdesk.api.standup.save_settings"
        result = call_as_user(
            MANAGER[0],
            save,
            values={
                "departments": [{"department": department, "bot_channel": self.infra}]
            },
        )
        (row,) = result["departments"]
        self.assertEqual(row["bot_channel"], self.infra)
        self.assertIn(self.infra, [c["value"] for c in result["teams_channels"]])
        # sent without it: kept
        result = call_as_user(
            MANAGER[0], save, values={"departments": [{"department": department}]}
        )
        self.assertEqual(result["departments"][0]["bot_channel"], self.infra)
        # a channel the bot has left can't be newly picked
        self.channel(TEAM).db_set("active", 0)
        with self.assertRaises(frappe.ValidationError):
            call_as_user(
                MANAGER[0],
                save,
                values={
                    "departments": [
                        {"department": department, "bot_channel": self.general}
                    ]
                },
            )


class TestTheWorkflowLinksAreCleared(BotCase):
    """Release B's migrate patch: the links saved in the removed Workflow URL fields are cleared
    (the password store, the settings' stored values, the stand-up departments' old column),
    and running it again changes nothing."""

    def saved(self) -> dict:
        """What is left of the links: password rows, the settings' stored values and the
        departments' old column."""
        from helpdesk.patches.v16_0_3 import remove_teams_workflow_links as patch_

        Auth = frappe.qb.Table("__Auth")
        auth = list(
            frappe.qb.from_(Auth)
            .select(Auth.doctype, Auth.fieldname)
            .where(
                (
                    (Auth.doctype == patch_.CHAT_SETTINGS)
                    & Auth.fieldname.isin(patch_.CHAT_FIELDS)
                )
                | (
                    (Auth.doctype == patch_.STANDUP_DEPARTMENT)
                    & (Auth.fieldname == patch_.STANDUP_FIELD)
                )
            )
            .run()
        )
        Singles = frappe.qb.DocType("Singles")
        singles = (
            frappe.qb.from_(Singles)
            .select(Singles["field"])
            .where(Singles.doctype == patch_.CHAT_SETTINGS)
            .where(Singles["field"].isin(patch_.CHAT_FIELDS))
            .run(pluck=True)
        )
        column = []
        if frappe.db.has_column(patch_.STANDUP_DEPARTMENT, patch_.STANDUP_FIELD):
            table = frappe.qb.DocType(patch_.STANDUP_DEPARTMENT)
            column = (
                frappe.qb.from_(table)
                .select(table.name)
                .where(table[patch_.STANDUP_FIELD].isnotnull())
                .run(pluck=True)
            )
        return {"auth": auth, "singles": singles, "column": column}

    def test_the_saved_links_are_cleared_and_again_changes_nothing(self):
        from frappe.utils.password import get_decrypted_password, set_encrypted_password

        from helpdesk.patches.v16_0_3 import remove_teams_workflow_links as patch_

        enable_chat_notifications("Microsoft Teams")  # the Slack token stays
        department = make_department("One Bot Workflows Gone").name
        (row,) = set_standup_settings(
            departments=[{"department": department}]
        ).departments
        url = "https://prod-01.westeurope.logic.azure.com/workflows/x/paths/invoke?sig=old"
        for field in patch_.CHAT_FIELDS:
            set_encrypted_password(
                patch_.CHAT_SETTINGS, patch_.CHAT_SETTINGS, url, field
            )
            Singles = frappe.qb.Table("tabSingles")
            frappe.qb.into(Singles).columns("doctype", "field", "value").insert(
                patch_.CHAT_SETTINGS, field, "*****"
            ).run()
        set_encrypted_password(
            patch_.STANDUP_DEPARTMENT, row.name, url, patch_.STANDUP_FIELD
        )
        if frappe.db.has_column(patch_.STANDUP_DEPARTMENT, patch_.STANDUP_FIELD):
            table = frappe.qb.DocType(patch_.STANDUP_DEPARTMENT)
            frappe.qb.update(table).set(table[patch_.STANDUP_FIELD], "*****").where(
                table.name == row.name
            ).run()
        self.assertEqual(len(self.saved()["auth"]), 3)

        patch_.execute()
        self.assertEqual(self.saved(), {"auth": [], "singles": [], "column": []})
        # the settings' own secret is untouched
        self.assertEqual(
            get_decrypted_password(
                patch_.CHAT_SETTINGS, patch_.CHAT_SETTINGS, "slack_bot_token"
            ),
            "xoxb-test-token",
        )

        patch_.execute()  # again: nothing left to clear, no error
        self.assertEqual(self.saved(), {"auth": [], "singles": [], "column": []})

    def test_a_site_without_the_old_column_is_fine(self):
        from helpdesk.patches.v16_0_3 import remove_teams_workflow_links as patch_

        with patch.object(frappe.db, "has_column", return_value=False) as asked:
            patch_.execute()
        asked.assert_called_once_with(patch_.STANDUP_DEPARTMENT, patch_.STANDUP_FIELD)

    def test_the_workflow_fields_are_gone(self):
        self.assertFalse(
            frappe.get_meta("HD Chat Settings").has_field("teams_direct_webhook")
        )
        self.assertFalse(
            frappe.get_meta("HD Chat Settings").has_field("teams_channel_webhook")
        )
        self.assertFalse(
            frappe.get_meta("HD Standup Department").has_field("channel_webhook")
        )
