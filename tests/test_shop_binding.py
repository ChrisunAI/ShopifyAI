import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from shared import actions, state
from shared.storage import Store, instant, now


class ShopBindingTest(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.a = Store(Path(sandbox.name), "shop-a.myshopify.com")
        self.b = Store(Path(sandbox.name), "shop-b.myshopify.com")
        for store, primary in ((self.a, "shop-a.example"), (self.b, "shop-b.example")):
            state.initialize(store, primary, "live", "trial")
            store.text("evidence/admin.txt", "Synthetic admin domain observation")
            store.text("evidence/backup.txt", "Synthetic backup")
        self.evidence = "evidence/admin.txt"
        self.observation_number = 0

    def observed(self, shop, stamp=None):
        self.observation_number += 1
        ref = f"evidence/admin-{self.observation_number}.txt"
        shop.text(ref, f"Observed {shop.shop}")
        return dict(shop_domain=shop.shop, checked_at=stamp or now(), evidence=ref)

    def bind(self, store):
        return state.bind(store, self.observed(store))["id"]

    def prepare(self, store, binding_id=None, admin_check=None):
        return actions.prepare(store, "pages", "page-10", {"title": "Old"}, {"title": "New"},
                               "Shopify 后台 / 政策", "evidence/backup.txt",
                               binding_id=binding_id, admin_check=admin_check)

    def test_start_and_resume_require_the_explicit_current_binding(self):
        for menu in ("1", "2", "3", "4"):
            with self.assertRaisesRegex(ValueError, "绑定"):
                state.route(self.a, menu=menu)
        a_id = self.bind(self.a)
        b_id = self.bind(self.b)
        with self.assertRaisesRegex(ValueError, "绑定"):
            state.route(self.b, menu="2", binding_id=a_id)
        with self.assertRaisesRegex(ValueError, r"shop-a.myshopify.com.*shop-b.myshopify.com"):
            state.bind(self.a, self.observed(self.b))
        self.assertEqual(state.route(self.b, menu="2", binding_id=b_id)["shop"], self.b.shop)
        with self.assertRaisesRegex(ValueError, "重新核对"):
            state.route(self.b, command="继续", binding_id=b_id)

    def test_write_mismatch_pauses_bound_shop_and_keeps_other_shop_untouched(self):
        a_id = self.bind(self.a)
        self.bind(self.b)
        with self.assertRaisesRegex(ValueError, r"shop-a.myshopify.com.*shop-b.myshopify.com"):
            self.prepare(self.a, a_id, self.observed(self.b))
        self.assertTrue(self.a.read("run-state.json")["paused"])
        self.assertFalse(self.b.read("run-state.json")["paused"])
        self.assertFalse(list((self.a.path / "actions").glob("*.json")))
        with self.assertRaisesRegex(ValueError, "绑定"):
            self.prepare(self.a, a_id, self.observed(self.a))
        new_id = self.bind(self.a)
        state.route(self.a, menu="2", command="继续", binding_id=new_id)
        self.assertEqual(self.prepare(self.a, new_id, self.observed(self.a))["status"], "prepared")

    def test_write_reuses_active_session_binding_and_rejects_stale_or_invalid_bind(self):
        a_id = self.bind(self.a)
        # Routine writes reuse active 60-min session binding without forcing redundant domain checks
        self.assertEqual(self.prepare(self.a, a_id)["status"], "prepared")
        old = (instant(now()) - timedelta(minutes=65)).isoformat()
        with self.assertRaisesRegex(ValueError, "核对"):
            self.prepare(self.a, a_id, self.observed(self.a, old))
        with self.assertRaisesRegex(ValueError, "myshopify"):
            state.bind(self.a, dict(self.observed(self.a), shop_domain="shop-a.example"))

    def test_new_chat_recovers_pending_write_and_invalidates_old_binding(self):
        first = self.bind(self.a)
        state.phase(self.a, "connect", "done_verified", "Codex", evidence=[self.evidence], binding_id=first)
        state.phase(self.a, "check", "running", "Codex", next_action="核对店铺政策改动后再继续企业校验", binding_id=first)
        item = self.prepare(self.a, first, self.observed(self.a))
        state.route(self.a, command="暂停", binding_id=first)
        new = self.bind(self.a)
        checkpoint = state.route(self.a, menu="2", command="继续", binding_id=new)
        self.assertEqual(checkpoint["pending_actions"][0]["id"], item["id"])
        self.assertEqual(checkpoint["next_action"], "核对店铺政策改动后再继续企业校验")
        with self.assertRaisesRegex(ValueError, "绑定"):
            state.phase(self.a, "check", "blocked", "旧聊天", next_action="不可覆盖", binding_id=first)
        with self.assertRaisesRegex(ValueError, "绑定"):
            self.prepare(self.a, first, self.observed(self.a))
        result = actions.verify(self.a, item["id"], {"title": "New"}, self.evidence, now(),
                                reconcile=True, binding_id=new, admin_check=self.observed(self.a))
        self.assertEqual(result["status"], "verified")
        self.assertEqual(state.route(self.a, binding_id=new)["pending_actions"], [])

    def test_readback_cannot_be_accepted_from_another_shop(self):
        a_id = self.bind(self.a)
        item = self.prepare(self.a, a_id, self.observed(self.a))
        with self.assertRaisesRegex(ValueError, r"shop-a.myshopify.com.*shop-b.myshopify.com"):
            actions.verify(self.a, item["id"], {"title": "New"}, self.evidence, now(),
                           binding_id=a_id, admin_check=self.observed(self.b))
        self.assertEqual(self.a.read(f"actions/{item['id']}.json")["status"], "prepared")


    def test_high_risk_publish_still_requires_fresh_admin_evidence(self):
        a_id = self.bind(self.a)
        observation = self.observed(self.a)
        # Routine prepare + verify can reuse session binding
        item = self.prepare(self.a, a_id, observation)
        verified = actions.verify(self.a, item["id"], {"title": "New"}, self.evidence, now(),
                                  binding_id=a_id)
        self.assertEqual(verified["status"], "verified")
        # High-risk publish rejects missing or reused admin evidence
        with self.assertRaisesRegex(ValueError, "高风险"):
            actions.prepare(self.a, "publish", "theme-1", {"theme_snapshot": "x"}, {"role": "live"},
                            "Shopify 后台 / 主题", "evidence/backup.txt", binding_id=a_id)
        with self.assertRaisesRegex(ValueError, "新采集"):
            actions.prepare(self.a, "publish", "theme-1", {"theme_snapshot": "x"}, {"role": "live"},
                            "Shopify 后台 / 主题", "evidence/backup.txt", binding_id=a_id, admin_check=observation)
