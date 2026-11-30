import json
import pathlib
import subprocess
import unittest

from shared import pages as pages_mod

ROOT = pathlib.Path(__file__).resolve().parents[1]


class V101CheckoutBlogDnsAndHandoffTest(unittest.TestCase):
    def test_en_and_localized_nav_use_blog_in_both_header_and_footer(self):
        sample_output = {
            "about": {"title": "About Us", "path": "/pages/about-us", "handle": "about-us"},
            "faq": {"title": "FAQ", "path": "/pages/faq", "handle": "faq"},
            "contact": {"title": "Contact", "path": "/pages/contact", "handle": "contact"},
            "privacy": {"title": "Privacy Policy", "path": "/policies/privacy-policy", "handle": "privacy-policy", "shopify_policy": "Privacy Policy"},
            "terms": {"title": "Terms of Service", "path": "/policies/terms-of-service", "handle": "terms-of-service", "shopify_policy": "Terms of Service"},
        }
        en_nav = pages_mod.build_navigation_plan(sample_output, set(sample_output), "", language="en")
        header_titles = [item["title"] for item in en_nav["header_menu"]]
        footer_titles = [item["title"] for item in en_nav["footer_menus"]["company_and_legal"]]

        self.assertEqual(header_titles[:3], ["Home", "Shop All", "Blog"])
        self.assertNotIn("Journal", header_titles)
        self.assertIn("Blog", footer_titles)
        self.assertNotIn("Journal", footer_titles)
        self.assertEqual(en_nav["header_menu"][2]["url"], "/blogs/news")

        fr_nav = pages_mod.build_navigation_plan(sample_output, set(sample_output), "/fr-fr", language="fr")
        fr_header_titles = [item["title"] for item in fr_nav["header_menu"]]
        fr_footer_titles = [item["title"] for item in fr_nav["footer_menus"]["company_and_legal"]]
        self.assertEqual(fr_header_titles[:3], ["Accueil", "Tous les produits", "Guides & Conseils"])
        self.assertEqual(fr_nav["header_menu"][2]["url"], "/fr-fr/blogs/news")
        self.assertIn("Guides & Conseils", fr_footer_titles)

    def test_browser_reference_pin_allows_fake_ip_proxy_with_public_dns_and_blocks_private_ip(self):
        script = f"""
import {{ referencePin, isFakeIpProxyAddress }} from '{(ROOT / "scripts/browser.mjs").as_uri()}';

const out = {{}};
out.fakeIpDetected = isFakeIpProxyAddress('198.18.0.42') && !isFakeIpProxyAddress('127.0.0.1');

// 1) Normal public IPv4
out.direct = await referencePin(new URL('https://dozeveil.com'), {{
  lookupFn: async () => [{{ address: '23.227.38.65' }}],
  publicResolveFn: async () => [],
}});

// 2) Fake-IP proxy (198.18.x.x) verified by public DNS
out.proxy = await referencePin(new URL('https://dozeveil.com'), {{
  lookupFn: async () => [{{ address: '198.18.0.42' }}],
  publicResolveFn: async () => ['23.227.38.65'],
}});

// 3) Real private IP (127.0.0.1) must still be blocked
try {{
  await referencePin(new URL('https://localhost.example'), {{
    lookupFn: async () => [{{ address: '127.0.0.1' }}],
    publicResolveFn: async () => ['23.227.38.65'],
  }});
  out.privateBlocked = false;
}} catch (err) {{
  out.privateBlocked = String(err.message).includes('本地地址');
}}

// 4) Fake-IP when public DNS fails must still be blocked
try {{
  await referencePin(new URL('https://internal.invalid'), {{
    lookupFn: async () => [{{ address: '198.18.0.99' }}],
    publicResolveFn: async () => {{ throw new Error('ENOTFOUND'); }},
  }});
  out.fakeIpWithoutPublicDnsBlocked = false;
}} catch (err) {{
  out.fakeIpWithoutPublicDnsBlocked = String(err.message).includes('本地地址');
}}

console.log(JSON.stringify(out));
"""
        proc = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
        data = json.loads(proc.stdout.strip())
        self.assertTrue(data["fakeIpDetected"])
        self.assertEqual(data["direct"], {"hostname": "dozeveil.com", "address": "23.227.38.65", "viaProxy": False})
        self.assertEqual(data["proxy"], {"hostname": "dozeveil.com", "address": "23.227.38.65", "viaProxy": True})
        self.assertTrue(data["privateBlocked"])
        self.assertTrue(data["fakeIpWithoutPublicDnsBlocked"])

    def test_qa_checkout_blocks_when_checkout_logo_or_policies_marked_false(self):
        qa_src = (ROOT / "shared/qa.py").read_text(encoding="utf-8")
        self.assertIn('row.get("checkout_logo_ok") is not False', qa_src)
        self.assertIn('row.get("checkout_policies_verified") is not False', qa_src)

    def test_skills_enforce_zero_gap_handoff_checkout_logo_and_top_nav_blog(self):
        guide = (ROOT / ".agents/skills/sf-guide/SKILL.md").read_text(encoding="utf-8")
        design = (ROOT / ".agents/skills/sf-design/SKILL.md").read_text(encoding="utf-8")
        pages_skill = (ROOT / ".agents/skills/sf-pages/SKILL.md").read_text(encoding="utf-8")
        qa_skill = (ROOT / ".agents/skills/sf-qa/SKILL.md").read_text(encoding="utf-8")
        brand_skill = (ROOT / ".agents/skills/sf-brand/SKILL.md").read_text(encoding="utf-8")

        self.assertIn("零断层硬铁律", guide)
        self.assertIn("Settings → Checkout → Customize", design)
        self.assertIn("英文市场统一使用 `Blog`", pages_skill)
        self.assertIn("同时挂载到顶部主导航", pages_skill)
        self.assertIn("Visible", pages_skill)
        self.assertIn("checkout_logo_ok", qa_skill)
        self.assertIn("Terms and policies", qa_skill)
        self.assertIn("sf-gmc", qa_skill)
        self.assertIn("精简骨架预览", brand_skill)


if __name__ == "__main__":
    unittest.main()
