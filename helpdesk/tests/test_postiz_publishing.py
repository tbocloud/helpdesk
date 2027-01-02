"""Publishing through Postiz (docs/postiz-publishing.md), with Postiz mocked by FakePostiz:
no real Postiz call."""

from unittest.mock import patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime
from urllib3.exceptions import MaxRetryError, NewConnectionError, ProtocolError

from helpdesk.api import postiz as postiz_api
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    content_project_for,
)
from helpdesk.helpdesk.report.content_delivery.content_delivery import execute
from helpdesk.integrations import publishing
from helpdesk.integrations.postiz import channels, poll, publisher
from helpdesk.test_utils import (
    FakePostiz,
    attach_media,
    create_customer,
    enable_postiz,
    hold_commits,
    make_approved_post,
    make_customer_branch,
    make_customer_project,
    make_department,
    make_dm_head,
    make_postiz_channel,
    make_sales_employee,
    make_tasky_user,
    run_as_user,
)

CUSTOMER = "Postiz Publish Client"
MANAGER = "postiz.manager@postiz.example"
MEMBER = "postiz.member@postiz.example"
SALES = "postiz.sales@postiz.example"
HEAD = "postiz.head@postiz.example"
ENQUEUE = "frappe.enqueue"
NOTIFY = "helpdesk.integrations.publishing.notify_users"
SLEEP = "helpdesk.integrations.postiz.publisher.time.sleep"


def postiz_post(post_id="pz-1", state="PUBLISHED", **values):
    """One post as Postiz's GET /posts lists it."""
    return {
        "id": post_id,
        "content": "x",
        "state": state,
        "releaseURL": "https://www.linkedin.com/feed/update/1",
        "error": None,
        "integration": {"id": "int-1"},
        **values,
    }


class PostizCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        enable_postiz()
        create_customer(CUSTOMER)
        make_tasky_user(MANAGER, "Postiz Manager")
        make_tasky_user(MEMBER, "Postiz Member")
        make_sales_employee(SALES, "Postiz Sales")
        make_dm_head(HEAD, "Postiz Head")
        digital = make_department("Digital")
        self.post = make_approved_post("Monday offer", CUSTOMER)
        self.project = content_project_for(CUSTOMER)
        project = frappe.get_doc("Project", self.project)
        project.custom_department = digital.name
        project.append("users", {"user": MANAGER, "custom_role": "Project Manager"})
        project.append("users", {"user": MEMBER, "custom_role": "Graphic Designer"})
        project.save(ignore_permissions=True)
        self.channel = make_postiz_channel(self.project)
        for target, value in ((ENQUEUE, None), (SLEEP, None)):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake(self, **routes):
        fake = FakePostiz(routes)
        patcher = fake.patch()
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def rows(self):
        return {
            r.postiz_channel: r
            for r in frappe.get_doc("HD Content Post", self.post.name).meta_publishes
            if r.provider == "Postiz"
        }

    def send(self, channels=None, **kwargs):
        publisher.queue(self.post.name, channels or [self.channel.name], **kwargs)
        publishing.process_post(self.post.name)
        return self.rows()[(channels or [self.channel.name])[0]]

    def post_doc(self):
        return frappe.get_doc("HD Content Post", self.post.name)


class TestPostizSettings(PostizCase):
    def test_the_key_is_write_only_and_the_webhook_url_carries_the_secret(self):
        answer = postiz_api.save_settings({"enabled": 1, "api_key": "new-key"})
        self.assertTrue(answer["secrets"]["api_key"]["set"])
        self.assertNotIn("new-key", frappe.as_json(answer))
        secret = frappe.get_doc("HD Postiz Settings").get_password("webhook_secret")
        self.assertIn(
            f"helpdesk.api.postiz.webhook?token={secret}", answer["webhook_url"]
        )
        # saving without a key keeps the one there
        postiz_api.save_settings({"enabled": 1})
        self.assertEqual(
            frappe.get_doc("HD Postiz Settings").get_password("api_key"), "new-key"
        )

    def test_test_connection_sends_the_raw_key(self):
        fake = self.fake(**{"GET is-connected": {"connected": True}})
        self.assertTrue(postiz_api.test_connection()["ok"])
        self.assertEqual(fake.headers[0], {"Authorization": "postiz-key"})

    def test_only_system_managers_change_the_settings(self):
        with self.assertRaises(frappe.PermissionError):
            run_as_user(MANAGER, lambda: postiz_api.save_settings({"enabled": 0}))


class TestPostizChannels(PostizCase):
    INTEGRATIONS = [
        {
            "id": "int-1",
            "identifier": "linkedin-page",
            "name": "Client Page",
            "profile": "client-co",
        },
        {
            "id": "int-2",
            "identifier": "youtube",
            "name": "Client TV",
            "profile": "@clienttv",
            "picture": "p.png",
        },
        {"id": "int-3", "identifier": "instagram", "name": "Client IG"},
        {"id": "int-4", "identifier": "threads", "name": "Off", "disabled": True},
    ]

    def test_refresh_lists_free_channels_and_never_facebook_or_instagram(self):
        self.fake(**{"GET integrations": self.INTEGRATIONS})
        free = run_as_user(MANAGER, lambda: postiz_api.refresh_channels(self.project))[
            "free"
        ]
        self.assertEqual([c["id"] for c in free], ["int-2"])
        self.assertEqual(free[0]["platform"], "YouTube")

    def test_adding_a_channel_keeps_its_profile_link_and_text_limit(self):
        fake = self.fake(
            **{
                "GET integrations": self.INTEGRATIONS,
                "GET integration-settings/int-2": {"output": {"maxLength": 4800}},
            }
        )
        run_as_user(MANAGER, lambda: postiz_api.add_channels(self.project, ["int-2"]))
        doc = frappe.get_doc("HD Postiz Channel", {"postiz_integration_id": "int-2"})
        self.assertEqual(doc.profile_url, "https://www.youtube.com/@clienttv")
        self.assertEqual(
            (doc.max_length, doc.customer, doc.connected_by), (4800, CUSTOMER, MANAGER)
        )
        self.assertIn("integration-settings/int-2", fake.paths("GET"))

    def test_a_claimed_or_instagram_channel_cant_be_added(self):
        self.fake(**{"GET integrations": self.INTEGRATIONS})
        for taken in ("int-1", "int-3"):
            with self.assertRaises(frappe.ValidationError):
                channels.add(self.project, [taken])

    def test_refresh_marks_removed_and_disabled_channels(self):
        gone = make_postiz_channel(self.project, "Threads", "int-9")
        off = make_postiz_channel(self.project, "Threads", "int-4")
        self.fake(**{"GET integrations": self.INTEGRATIONS})
        channels.refresh(self.project)
        self.assertEqual(
            frappe.db.get_value("HD Postiz Channel", gone.name, "last_error"),
            "Removed in Postiz.",
        )
        self.assertEqual(
            frappe.db.get_value("HD Postiz Channel", off.name, "last_error"),
            "Disabled in Postiz.",
        )
        self.assertEqual(
            frappe.db.get_value("HD Postiz Channel", self.channel.name, "status"),
            "Connected",
        )

    def test_the_connect_link_comes_back_to_the_social_tab(self):
        fake = self.fake(
            **{"POST integrations/connect": {"url": "https://postiz.example/c/t"}}
        )
        answer = run_as_user(
            MANAGER, lambda: postiz_api.connect_link(self.project, "LinkedIn Page")
        )
        self.assertEqual(answer["url"], "https://postiz.example/c/t")
        body = fake.sent("POST", "integrations/connect")[0]
        self.assertEqual(body["integration"], "linkedin-page")
        self.assertTrue(
            body["redirectUrl"].endswith(f"/helpdesk/projects/{self.project}/social")
        )
        self.assertFalse(body["allowMultiple"])

    def test_bluesky_has_no_connect_link(self):
        self.fake()
        with self.assertRaises(frappe.ValidationError):
            channels.connect_link(self.project, "Bluesky")

    def test_members_and_sales_employees_cant_touch_channels(self):
        self.fake(**{"GET integrations": []})
        for user in (MEMBER, SALES):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(user, lambda: postiz_api.refresh_channels(self.project))
            with self.assertRaises(frappe.PermissionError):
                run_as_user(user, lambda: postiz_api.remove_channel(self.channel.name))

    def test_a_channel_with_waiting_posts_cant_be_removed(self):
        self.fake()
        publisher.queue(
            self.post.name,
            [self.channel.name],
            publish_at=add_to_date(now_datetime(), hours=1),
        )
        with self.assertRaises(frappe.ValidationError):
            channels.remove(self.channel.name)

    def test_channel_defaults_keep_only_known_values(self):
        youtube = make_postiz_channel(self.project, "YouTube", "int-y")
        saved = postiz_api.set_channel_defaults(
            youtube.name,
            {"visibility": "unlisted", "made_for_kids": "maybe", "api_key": "x"},
        )
        self.assertEqual(saved["defaults"], {"visibility": "unlisted"})

    def test_a_branch_channel_never_gets_another_branchs_post(self):
        kochi_project = make_customer_project(CUSTOMER, "Postiz Client - Kochi")
        kochi = make_customer_branch(CUSTOMER, "Kochi", project=kochi_project)
        other = make_customer_branch(CUSTOMER, "Calicut")
        kochi_channel = make_postiz_channel(kochi_project, "Threads", "int-k")
        self.assertEqual(kochi_channel.branch, kochi.name)
        kochi_post = make_approved_post("Kochi offer", CUSTOMER, branch=kochi.name)
        calicut_post = make_approved_post("Calicut offer", CUSTOMER, branch=other.name)
        names = lambda post: [
            c.name for c in publisher.channels_for(post)
        ]  # noqa: E731
        self.assertEqual(names(kochi_post), [kochi_channel.name])
        self.assertNotIn(kochi_channel.name, names(calicut_post))
        self.assertNotIn(kochi_channel.name, names(self.post))


class TestPostizQueueing(PostizCase):
    def test_members_and_sales_employees_cant_publish(self):
        self.fake()
        for user in (MEMBER, SALES):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(
                    user, lambda: publisher.queue(self.post.name, [self.channel.name])
                )

    def test_a_post_that_isnt_approved_cant_be_queued(self):
        self.fake()
        frappe.db.set_value(
            "HD Content Post", self.post.name, "status", "Client Review"
        )
        with self.assertRaises(frappe.ValidationError):
            publisher.queue(self.post.name, [self.channel.name])
        self.assertEqual(self.rows(), {})

    def test_a_post_no_longer_approved_at_its_time_fails(self):
        self.fake()
        publisher.queue(self.post.name, [self.channel.name])
        frappe.db.set_value(
            "HD Content Post", self.post.name, "status", "Changes Requested"
        )
        with patch(NOTIFY):
            publishing.process_post(self.post.name)
        row = self.rows()[self.channel.name]
        self.assertEqual(row.status, "Failed")
        self.assertIn("no longer approved", row.error)

    def test_early_refusals(self):
        self.fake()
        youtube = make_postiz_channel(self.project, "YouTube", "int-y")
        threads = make_postiz_channel(self.project, "Threads", "int-t")
        bluesky = make_postiz_channel(self.project, "Bluesky", "int-b")
        tiktok = make_postiz_channel(self.project, "TikTok", "int-tt")
        attach_media(self.post.name, "a.jpg")
        cases = [
            (youtube, {"made_for_kids": "no"}, "YouTube takes one video"),
            (tiktok, {"privacy_level": "SELF_ONLY"}, "TikTok takes a video"),
        ]
        for channel, settings, message in cases:
            with self.assertRaisesRegex(frappe.ValidationError, message):
                publisher.queue(
                    self.post.name, [channel.name], settings={channel.name: settings}
                )
        for name in ("b.jpg", "c.jpg", "d.jpg", "e.jpg"):
            attach_media(self.post.name, name)
        with self.assertRaisesRegex(frappe.ValidationError, "up to 4 images"):
            publisher.queue(self.post.name, [bluesky.name])
        self.post.db_set("caption", "<p>" + "long " * 120 + "</p>")
        with self.assertRaisesRegex(frappe.ValidationError, "up to 500 characters"):
            publisher.queue(self.post.name, [threads.name])

    def test_youtube_needs_a_title_and_the_made_for_kids_answer(self):
        self.fake()
        youtube = make_postiz_channel(self.project, "YouTube", "int-y")
        attach_media(self.post.name, "clip.mp4")
        with self.assertRaisesRegex(frappe.ValidationError, "made for kids"):
            publisher.queue(self.post.name, [youtube.name])
        with self.assertRaisesRegex(frappe.ValidationError, "2 to 100"):
            publisher.queue(
                self.post.name,
                [youtube.name],
                settings={youtube.name: {"made_for_kids": "no", "title": "x"}},
            )

    def test_a_long_copy_line_still_offers_youtube_to_retitle(self):
        youtube = make_postiz_channel(self.project, "YouTube", "int-y")
        attach_media(self.post.name, "clip.mp4")
        frappe.db.set_value("HD Content Post", self.post.name, "title", "x" * 120)
        state = postiz_api.get_publish_state(self.post.name)
        offered = {c["name"]: c for c in state["channels"]}
        self.assertIsNone(offered[youtube.name]["problem"])
        self.assertEqual(state["title_limits"], {"youtube": [2, 100], "tiktok": 90})

    def test_tiktok_needs_a_privacy_level_postiz_knows(self):
        self.fake()
        tiktok = make_postiz_channel(self.project, "TikTok", "int-tt")
        attach_media(self.post.name, "clip.mp4")
        with self.assertRaisesRegex(frappe.ValidationError, "who can see"):
            publisher.queue(
                self.post.name,
                [tiktok.name],
                settings={tiktok.name: {"privacy_level": "EVERYONE"}},
            )

    def test_tiktok_is_refused_for_an_indian_client(self):
        self.fake()
        frappe.db.set_value("HD Customer", CUSTOMER, "country", "India")
        tiktok = make_postiz_channel(self.project, "TikTok", "int-tt")
        attach_media(self.post.name, "clip.mp4")
        with self.assertRaisesRegex(frappe.ValidationError, "blocked in India"):
            publisher.queue(
                self.post.name,
                [tiktok.name],
                settings={tiktok.name: {"privacy_level": "SELF_ONLY"}},
            )

    def test_a_mov_video_and_a_too_big_image_are_refused(self):
        self.fake()
        attach_media(self.post.name, "clip.mov")
        with self.assertRaisesRegex(frappe.ValidationError, "Convert clip.mov to .mp4"):
            publisher.queue(self.post.name, [self.channel.name])
        frappe.db.delete("File", {"attached_to_name": self.post.name})
        big = attach_media(self.post.name, "big.jpg")
        frappe.db.set_value("File", big.name, "file_size", 11 * 1024 * 1024)
        with self.assertRaisesRegex(frappe.ValidationError, "too big"):
            publisher.queue(self.post.name, [self.channel.name])

    def test_scheduling_waits_and_cancelling_takes_it_off(self):
        fake = self.fake()
        later = add_to_date(now_datetime(), hours=3)
        publisher.queue(self.post.name, [self.channel.name], publish_at=later)
        self.assertEqual(self.post_doc().status, "Scheduled")
        self.assertEqual(
            get_datetime(self.post_doc().meta_publish_on), get_datetime(later)
        )
        publishing.publish_due()
        self.assertEqual(fake.paths("POST"), [])
        publisher.cancel_queued(self.post.name)
        self.assertEqual(self.rows(), {})
        self.assertEqual(self.post_doc().status, "Approved")

    def test_cancelling_postiz_targets_leaves_meta_rows(self):
        self.fake()
        self.post.reload()
        self.post.append(
            "meta_publishes",
            {
                "target": "Facebook",
                "provider": "Meta",
                "status": "Queued",
                "publish_at": add_to_date(now_datetime(), hours=3),
            },
        )
        self.post.save(ignore_permissions=True)
        publisher.queue(
            self.post.name,
            [self.channel.name],
            publish_at=add_to_date(now_datetime(), hours=3),
        )
        publisher.cancel_queued(self.post.name)
        self.assertEqual(
            [r.target for r in self.post_doc().meta_publishes], ["Facebook"]
        )


class TestPostizSending(PostizCase):
    def test_a_post_goes_to_postiz_once_and_becomes_sent(self):
        fake = self.fake()
        attach_media(self.post.name, "a.jpg")
        row = self.send()
        self.assertEqual((row.status, row.external_id), ("Sent", "pz-1"))
        self.assertEqual(fake.paths("POST"), ["upload", "posts"])
        body = fake.sent("POST", "posts")[0]
        self.assertEqual(body["type"], "now")
        entry = body["posts"][0]
        self.assertEqual(entry["integration"], {"id": "int-1"})
        self.assertEqual(entry["settings"]["__type"], "linkedin-page")
        self.assertEqual(
            entry["value"][0]["image"],
            [{"id": "m1", "path": "https://postiz.example/uploads/m1.jpg"}],
        )
        self.assertEqual(
            entry["value"][0]["content"], "Fresh Monday offer\n\n#sale #summer"
        )
        # a second run finds nothing due: never sent twice
        publishing.process_post(self.post.name)
        publishing.publish_due()
        self.assertEqual(fake.paths("POST").count("posts"), 1)

    def test_a_malayalam_caption_goes_out_unchanged(self):
        fake = self.fake()
        self.post.db_set({"caption": "<p>പുതിയ ഓഫർ ഇന്ന്</p>", "hashtags": ""})
        self.send()
        self.assertEqual(
            fake.sent("POST", "posts")[0]["posts"][0]["value"][0]["content"],
            "പുതിയ ഓഫർ ഇന്ന്",
        )

    def test_youtube_gets_its_title_and_made_for_kids(self):
        fake = self.fake()
        youtube = make_postiz_channel(self.project, "YouTube", "int-y")
        attach_media(self.post.name, "clip.mp4")
        self.send([youtube.name], settings={youtube.name: {"made_for_kids": "no"}})
        settings = fake.sent("POST", "posts")[0]["posts"][0]["settings"]
        self.assertEqual(
            settings,
            {
                "__type": "youtube",
                "title": "Monday offer",
                "type": "public",
                "selfDeclaredMadeForKids": "no",
            },
        )

    def test_a_transient_error_waits_then_fails_with_a_notice(self):
        self.fake(**{"POST upload": {"_status": 503}})
        attach_media(self.post.name, "a.jpg")
        publisher.queue(self.post.name, [self.channel.name])
        with patch(NOTIFY) as notify:
            publishing.process_post(self.post.name)
            row = self.rows()[self.channel.name]
            self.assertEqual((row.status, row.attempts), ("Queued", 1))
            self.assertIsNotNone(row.next_try_on)
            for _try in range(2):
                frappe.db.set_value("HD Content Publish", row.name, "next_try_on", None)
                publishing.process_post(self.post.name)
        row = self.rows()[self.channel.name]
        self.assertEqual((row.status, row.attempts), ("Failed", 3))
        people = notify.call_args.args[0]
        self.assertIn(HEAD, people)

    def test_the_hourly_limit_doesnt_use_up_a_try(self):
        self.fake(**{"POST posts": {"_status": 429, "msg": "limit"}})
        row = self.send()
        self.assertEqual((row.status, row.attempts), ("Queued", 0))
        self.assertGreater(
            get_datetime(row.next_try_on), add_to_date(now_datetime(), minutes=50)
        )

    def test_a_lost_answer_is_looked_up_never_resent(self):
        fake = self.fake(
            **{
                "POST posts": requests.Timeout(),
                "GET posts": {
                    "posts": [
                        postiz_post(
                            "pz-7",
                            "QUEUE",
                            content="<p>Fresh Monday offer</p><p>#sale #summer</p>",
                        )
                    ]
                },
            }
        )
        row = self.send()
        self.assertEqual((row.status, row.external_id), ("Sent", "pz-7"))
        self.assertEqual(fake.paths("POST").count("posts"), 1)

    def test_a_lost_answer_not_found_fails_and_says_check_postiz(self):
        self.fake(**{"POST posts": requests.Timeout(), "GET posts": {"posts": []}})
        with patch(NOTIFY):
            row = self.send()
        self.assertEqual(row.status, "Failed")
        self.assertIn("Check Postiz before trying again", row.error)

    def test_a_lost_answer_that_cant_be_looked_up_is_never_resent(self):
        dropped = requests.ConnectionError(
            ProtocolError("Connection aborted.", ConnectionResetError())
        )
        lost = (requests.ReadTimeout(), {"_status": 502}, dropped)
        # a 429 on the look-up would otherwise queue it for the next hour
        lookups = (requests.ReadTimeout(), {"_status": 503}, {"_status": 429})
        for answer, lookup in zip(lost, lookups, strict=True):
            with self.subTest(answer=answer, lookup=lookup), patch(NOTIFY):
                fake = self.fake(**{"POST posts": answer, "GET posts": lookup})
                row = self.send()
                self.assertEqual(row.status, "Failed")
                self.assertIn("Check Postiz before trying again", row.error)
                publishing.publish_due()
                self.assertEqual(fake.paths("POST").count("posts"), 1)

    def test_a_post_that_never_reached_postiz_is_tried_again(self):
        refused = requests.ConnectionError(
            MaxRetryError(None, "/posts", NewConnectionError(None, "refused"))
        )
        for answer in (refused, requests.ConnectTimeout()):
            with self.subTest(answer=answer):
                fake = self.fake(**{"POST posts": answer})
                row = self.send()
                self.assertEqual((row.status, row.attempts), ("Queued", 1))
                self.assertEqual(fake.paths("GET"), [])

    def test_cancelling_a_sent_target_deletes_it_in_postiz(self):
        fake = self.fake(**{"DELETE posts/": {}})
        self.send()
        publisher.cancel_queued(self.post.name, self.channel.name)
        self.assertEqual(fake.paths("DELETE"), ["posts/pz-1"])
        self.assertEqual(self.rows(), {})


class TestPostizAfterMeta(PostizCase):
    """A post Facebook already has, so it is Published."""

    FACEBOOK = "https://www.facebook.com/1"

    def setUp(self):
        super().setUp()
        self.post.reload()
        self.post.append(
            "meta_publishes",
            {"target": "Facebook", "provider": "Meta", "status": "Publishing"},
        )
        self.post.save(ignore_permissions=True)
        publishing.record_published(
            self.post.meta_publishes[0].name, {"permalink": self.FACEBOOK}
        )
        self.assertEqual(self.post_doc().status, "Published")

    def published_notes(self):
        return frappe.get_all(
            "Comment",
            {
                "reference_name": self.post.name,
                "content": ("like", "Published to%"),
            },
            pluck="content",
            order_by="creation asc",
        )

    def test_the_other_networks_can_still_be_sent_to(self):
        self.fake(**{"GET posts": {"posts": [postiz_post()]}})
        state = postiz_api.get_publish_state(self.post.name)
        self.assertIsNone(state["blocked_reason"])
        self.assertEqual(self.send().status, "Sent")
        self.assertEqual(self.post_doc().status, "Published")
        poll.poll_sent()
        post = self.post_doc()
        self.assertEqual(
            (post.status, post.published_url), ("Published", self.FACEBOOK)
        )
        self.assertEqual(
            set(frappe.parse_json(post.published_links)), {"Facebook", "LinkedIn Page"}
        )
        self.assertEqual(
            self.published_notes(),
            [
                "Published to Facebook by the hub.",
                "Published to LinkedIn Page by the hub.",
            ],
        )

    def test_scheduling_and_taking_off_leave_it_published(self):
        self.fake()
        publisher.queue(
            self.post.name,
            [self.channel.name],
            publish_at=add_to_date(now_datetime(), hours=3),
        )
        self.assertEqual(self.post_doc().status, "Published")
        publisher.cancel_queued(self.post.name)
        post = self.post_doc()
        self.assertEqual((post.status, post.meta_publish_on), ("Published", None))
        self.assertEqual(len(self.published_notes()), 1)

    def test_one_marked_published_by_hand_stays_out(self):
        self.fake()
        by_hand = make_approved_post("Posted by hand", CUSTOMER)
        by_hand.status = "Published"
        by_hand.published_url = "https://www.linkedin.com/feed/update/9"
        by_hand.save(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, "Only an approved post"):
            publisher.queue(by_hand.name, [self.channel.name])


class TestPostizCompletion(PostizCase):
    def sent(self, **routes):
        fake = self.fake(**routes)
        self.send()
        return fake

    def test_published_writes_the_link_back_and_the_report_counts_it(self):
        fake = self.sent(**{"GET posts": {"posts": [postiz_post()]}})
        poll.poll_sent()
        row = self.rows()[self.channel.name]
        self.assertEqual(
            (row.status, row.permalink),
            ("Published", "https://www.linkedin.com/feed/update/1"),
        )
        post = self.post_doc()
        self.assertEqual(
            (post.status, post.published_url),
            ("Published", "https://www.linkedin.com/feed/update/1"),
        )
        self.assertIsNotNone(post.published_on)
        # the range starts 5 minutes before the send, as Postiz drops the seconds
        params = next(
            k["params"] for m, p, k in fake.calls if m == "GET" and p == "posts"
        )
        sent_on = get_datetime(row.sent_on)
        self.assertEqual(
            params["startDate"], publisher.utc(add_to_date(sent_on, minutes=-5))
        )
        day = str(getdate(post.publish_on))
        _columns, rows, *_ = execute(
            {"from_date": day, "to_date": day, "customer": CUSTOMER}
        )
        self.assertEqual(rows[0]["published"], 1)

    def test_no_live_link_falls_back_to_the_profile(self):
        self.sent(**{"GET posts": {"posts": [postiz_post(releaseURL="")]}})
        poll.poll_sent()
        self.assertEqual(
            self.post_doc().published_url, "https://www.linkedin.com/company/client-co"
        )

    def test_an_error_may_be_live_and_marks_an_expired_channel(self):
        self.sent(
            **{
                "GET posts": {
                    "posts": [
                        postiz_post(state="ERROR", error="Refresh channel needed")
                    ]
                }
            }
        )
        with patch(NOTIFY) as notify:
            poll.poll_sent()
        row = self.rows()[self.channel.name]
        self.assertEqual(row.status, "Failed")
        self.assertIn(
            "Postiz may have published this: check Client LinkedIn Page.", row.error
        )
        self.assertEqual(
            frappe.db.get_value("HD Postiz Channel", self.channel.name, "status"),
            "Expired",
        )
        notify.assert_called_once()
        # Retry is a new queue: refused while the channel is expired
        with self.assertRaisesRegex(frappe.ValidationError, "reconnect"):
            publisher.queue(self.post.name, [self.channel.name])

    def test_a_post_removed_in_postiz_fails_at_once(self):
        self.sent(**{"GET posts": {"posts": []}})
        with patch(NOTIFY):
            poll.poll_sent()
        self.assertEqual(self.rows()[self.channel.name].error, "Removed in Postiz.")

    def test_a_post_still_queued_after_two_hours_fails(self):
        self.sent(**{"GET posts": {"posts": [postiz_post(state="QUEUE")]}})
        poll.poll_sent()
        self.assertEqual(self.rows()[self.channel.name].status, "Sent")
        row = self.rows()[self.channel.name]
        frappe.db.set_value(
            "HD Content Publish",
            row.name,
            "sent_on",
            add_to_date(now_datetime(), hours=-3),
        )
        with patch(NOTIFY):
            poll.poll_sent()
        self.assertIn("hasn't posted it", self.rows()[self.channel.name].error)

    def test_the_webhook_needs_the_secret_and_only_starts_the_poll(self):
        secret = frappe.get_doc("HD Postiz Settings").get_password("webhook_secret")
        with self.assertRaises(frappe.PermissionError):
            postiz_api.webhook("wrong")
        with patch(ENQUEUE) as enqueue:
            self.assertEqual(postiz_api.webhook(secret), {"ok": True})
        self.assertEqual(
            enqueue.call_args.args[0], "helpdesk.integrations.postiz.poll.poll_sent"
        )
