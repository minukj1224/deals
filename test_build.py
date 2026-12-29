"""build.py가 지켜야 할 규칙을 확인한다. 실행: python3 -m unittest -v"""

import datetime as dt
import unittest
from pathlib import Path

import build

TODAY = dt.date(2026, 12, 29)

SITE = {
    "name": "살까 말까 특가",
    "intro": "소개 글",
    "disclosure": "이 페이지는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
    "channel_name": "채널",
    "channel_url": "https://www.youtube.com/@example",
    "deals_link": "",
    "deals_link_label": "쿠팡 오늘의 특가 보기",
    "banner": "",
}


def deal(**changes):
    item = {
        "id": "d1",
        "no": 1,
        "title": "물티슈 100매 10팩",
        "verdict": "buy",
        "price": "9,900원",
        "unit_price": "1장당 9.9원",
        "compare": "비슷한 상품 3개는 1장당 13~16원이에요.",
        "reason": "개당 가격이 뚜렷하게 싸요.",
        "checked": "2026-12-29",
        "link": "https://link.coupang.com/a/abc",
        "from_short": True,
    }
    item.update(changes)
    return item


class CoupangLinkTest(unittest.TestCase):
    def test_partners_short_link_is_accepted(self):
        self.assertTrue(build.coupang_url_ok("https://link.coupang.com/a/abc"))

    def test_coupa_ng_link_is_accepted(self):
        self.assertTrue(build.coupang_url_ok("https://coupa.ng/abc"))

    def test_host_that_only_starts_with_coupang_is_rejected(self):
        self.assertFalse(build.coupang_url_ok("https://coupang.com.example.org/a"))

    def test_host_that_only_ends_with_coupang_letters_is_rejected(self):
        self.assertFalse(build.coupang_url_ok("https://notcoupang.com/a"))

    def test_plain_http_link_is_rejected(self):
        self.assertFalse(build.coupang_url_ok("http://link.coupang.com/a/abc"))


class EmbedCodeTest(unittest.TestCase):
    def test_partners_image_link_code_is_accepted(self):
        build.check_embed(
            '<a href="https://link.coupang.com/a/abc" target="_blank" referrerpolicy="unsafe-url">'
            '<img src="https://img1a.coupangcdn.com/image/x.jpg" alt="상품" width="120" height="240"></a>'
        )

    def test_dynamic_banner_code_is_accepted(self):
        build.check_embed(
            '<script src="https://ads-partners.coupang.com/g.js"></script>\n'
            '<script>\n    new PartnersCoupang.G({"id":1,"template":"carousel","trackingCode":"AF1","width":"680","height":"140"});\n</script>'
        )

    def test_script_from_another_site_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed('<script src="https://example.org/x.js"></script>')

    def test_protocol_relative_address_to_another_site_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed('<img src="//example.org/x.png">')

    def test_inline_script_other_than_banner_call_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed("<script>document.title = 'x'</script>")

    def test_event_handler_attribute_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed(
                '<a href="https://link.coupang.com/a/abc" onclick="steal()">x</a>'
            )

    def test_javascript_address_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed('<a href="javascript:alert(1)">x</a>')

    def test_frame_with_inline_document_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed('<iframe srcdoc="<p>x</p>"></iframe>')

    def test_tag_outside_the_allowed_set_is_rejected(self):
        with self.assertRaises(build.BuildError):
            build.check_embed('<form><input name="q"></form>')


class DealRulesTest(unittest.TestCase):
    def test_deal_that_ended_yesterday_is_marked_ended(self):
        deals = build.prepare_deals([deal(ends="2026-12-28")], TODAY)
        self.assertTrue(deals[0]["is_ended"])

    def test_deal_that_ends_today_is_still_live(self):
        deals = build.prepare_deals([deal(ends="2026-12-29")], TODAY)
        self.assertFalse(deals[0]["is_ended"])

    def test_deal_without_end_date_is_live(self):
        deals = build.prepare_deals([deal()], TODAY)
        self.assertFalse(deals[0]["is_ended"])

    def test_deal_taken_down_by_hand_is_marked_ended(self):
        deals = build.prepare_deals([deal(ended=True)], TODAY)
        self.assertTrue(deals[0]["is_ended"])

    def test_deal_without_number_fails_and_names_the_deal(self):
        broken = deal()
        del broken["no"]
        with self.assertRaises(build.BuildError) as caught:
            build.prepare_deals([broken], TODAY)
        self.assertIn("d1", str(caught.exception))

    def test_number_zero_fails(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(no=0)], TODAY)

    def test_number_written_as_text_fails(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(no="3")], TODAY)

    def test_two_deals_with_same_number_fail(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(id="a", no=4), deal(id="b", no=4)], TODAY)

    def test_missing_reason_fails_and_names_the_deal(self):
        broken = deal()
        del broken["reason"]
        with self.assertRaises(build.BuildError) as caught:
            build.prepare_deals([broken], TODAY)
        self.assertIn("d1", str(caught.exception))

    def test_unknown_verdict_fails(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(verdict="maybe")], TODAY)

    def test_link_to_another_site_fails(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(link="https://example.org/p/1")], TODAY)

    def test_short_address_must_be_youtube(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(short_url="https://example.org/v")], TODAY)

    def test_two_deals_with_same_id_fail(self):
        with self.assertRaises(build.BuildError):
            build.prepare_deals([deal(no=1), deal(no=2)], TODAY)

    def test_newest_checked_deal_comes_first(self):
        kept = build.prepare_deals(
            [deal(id="old", no=1, checked="2026-12-27"), deal(id="new", no=2, checked="2026-12-29")],
            TODAY,
        )
        self.assertEqual([d["id"] for d in kept], ["new", "old"])


class PageTest(unittest.TestCase):
    def page(self, deals=(), site=SITE, preview=False):
        return build.render(site, build.prepare_deals(list(deals), TODAY), TODAY, preview)

    def test_page_without_deals_still_shows_disclosure(self):
        self.assertIn(SITE["disclosure"], self.page())

    def test_page_without_deals_says_nothing_is_posted_yet(self):
        self.assertIn("아직 올린 특가가 없어요", self.page())

    def test_site_without_commission_wording_fails(self):
        site = dict(SITE, disclosure="좋은 상품을 소개합니다.")
        with self.assertRaises(build.BuildError):
            self.page(site=site)

    def test_title_markup_is_shown_as_text(self):
        html = self.page([deal(title="<b>굵게</b>")])
        self.assertIn("&lt;b&gt;굵게&lt;/b&gt;", html)
        self.assertNotIn("<b>굵게</b>", html)

    def test_first_short_deal_is_the_yellow_lead_label(self):
        html = self.page([deal(id="a", no=5), deal(id="b", no=3, checked="2026-12-28")])
        self.assertEqual(html.count('class="tag is-lead"'), 1)
        self.assertLess(html.index('id="no-5"'), html.index('id="no-3"'))
        self.assertIn('class="tag is-lead" id="no-5"', html)

    def test_number_is_shown_on_the_label(self):
        self.assertIn('<p class="no">12번</p>', self.page([deal(no=12)]))

    def test_label_can_be_reached_by_its_number(self):
        self.assertIn('id="no-12"', self.page([deal(no=12)]))

    def test_ended_deal_keeps_its_number_in_the_ended_list(self):
        html = self.page([deal(no=7, ends="2026-12-20")])
        self.assertIn("<li><b>7번</b> 물티슈 100매 10팩: 끝났어요.</li>", html)

    def test_ended_deal_has_no_label_and_no_link(self):
        html = self.page([deal(no=7, ends="2026-12-20", link="https://link.coupang.com/a/gone")])
        self.assertNotIn('id="no-7"', html)
        self.assertNotIn("link.coupang.com/a/gone", html)

    def test_live_deal_with_end_date_has_a_hidden_ended_line_ready(self):
        html = self.page([deal(no=7, ends="2027-01-04")])
        self.assertIn('<li data-for="no-7" hidden><b>7번</b> 물티슈 100매 10팩: 끝났어요.</li>', html)

    def test_ended_section_is_left_out_when_no_deal_can_end(self):
        self.assertNotIn("끝난 특가", self.page([deal(no=7)]))

    def test_page_with_only_ended_deals_says_nothing_is_posted(self):
        html = self.page([deal(no=7, ends="2026-12-20")])
        self.assertIn('<p class="empty">아직 올린 특가가 없어요', html)

    def test_buy_verdict_shows_buy_stamp(self):
        html = self.page([deal(verdict="buy")])
        self.assertIn('<p class="stamp stamp-buy">사세요</p>', html)

    def test_wait_verdict_shows_wait_stamp_and_no_buy_stamp(self):
        html = self.page([deal(verdict="wait")])
        self.assertIn('<p class="stamp stamp-wait">기다리<br>세요</p>', html)
        self.assertNotIn('<p class="stamp stamp-buy">', html)

    def test_deal_link_goes_to_the_given_coupang_address(self):
        html = self.page([deal(link="https://link.coupang.com/a/xyz")])
        self.assertIn('href="https://link.coupang.com/a/xyz"', html)

    def test_end_date_is_written_in_korean(self):
        html = self.page([deal(ends="2027-01-04")])
        self.assertIn("1월 4일까지", html)

    def test_live_page_has_no_preview_notice(self):
        self.assertNotIn("미리보기입니다", self.page([deal()]))

    def test_preview_page_says_it_is_a_preview(self):
        self.assertIn("미리보기입니다", self.page([deal(sample=True)], preview=True))

    def test_preview_page_does_not_link_out_to_coupang(self):
        html = self.page([deal(sample=True)], preview=True)
        self.assertNotIn('href="https://link.coupang.com', html)

    def test_live_page_refuses_example_deals(self):
        with self.assertRaises(build.BuildError):
            self.page([deal(sample=True)])

    def test_week_section_is_left_out_when_it_has_no_deals(self):
        self.assertNotIn("이번 주 특가", self.page([deal(from_short=True)]))

    def test_deal_not_from_a_short_goes_under_this_week(self):
        html = self.page([deal(from_short=False)])
        self.assertIn("이번 주 특가", html)

    def test_banner_code_from_another_site_fails(self):
        site = dict(SITE, banner='<script src="https://example.org/x.js"></script>')
        with self.assertRaises(build.BuildError):
            self.page(site=site)


class LocalPhotoTest(unittest.TestCase):
    """쿠팡 사진 코드 대신 저장소 docs/img 에 둔 상품 사진을 쓰는 경우."""

    def page(self, deals=(), preview=False):
        return build.render(SITE, build.prepare_deals(list(deals), TODAY), TODAY, preview)

    def test_local_photo_is_shown_with_the_product_name(self):
        page = self.page([deal(image="img/d1.jpg")])
        self.assertIn('<img src="img/d1.jpg" alt="물티슈 100매 10팩"', page)

    def test_local_photo_links_to_the_deal_as_a_sponsored_link(self):
        page = self.page([deal(image="img/d1.jpg")])
        self.assertIn('<a class="photo" href="https://link.coupang.com/a/abc" target="_blank" rel="sponsored noopener"', page)

    def test_local_photo_replaces_the_embed_code(self):
        code = '<iframe src="https://coupa.ng/abc" width="120" height="240"></iframe>'
        page = self.page([deal(image="img/d1.jpg", embed=code)])
        self.assertNotIn("<iframe", page)

    def test_photo_must_be_a_picture_inside_the_img_folder(self):
        for bad in ("../secret.jpg", "https://example.com/a.jpg", "img/../a.jpg", "img/a.gif", "img/a b.jpg", "a.jpg"):
            with self.assertRaises(build.BuildError) as ctx:
                build.prepare_deals([deal(image=bad)], TODAY)
            self.assertIn("image", str(ctx.exception))
            self.assertIn("d1", str(ctx.exception))

    def test_preview_shows_a_placeholder_instead_of_the_photo(self):
        page = self.page([deal(image="img/d1.jpg")], preview=True)
        self.assertNotIn("img/d1.jpg", page)

    def test_ended_deal_does_not_show_its_photo(self):
        page = self.page([deal(image="img/d1.jpg", ended=True)])
        self.assertNotIn("img/d1.jpg", page)

    def test_missing_photo_file_is_reported(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            deals = build.prepare_deals([deal(image="img/d1.jpg")], TODAY)
            with self.assertRaises(build.BuildError) as ctx:
                build.check_photos(deals, Path(tmp))
            self.assertIn("img/d1.jpg", str(ctx.exception))

    def test_photo_file_that_exists_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "img").mkdir()
            (Path(tmp) / "img" / "d1.jpg").write_bytes(b"x")
            build.check_photos(build.prepare_deals([deal(image="img/d1.jpg")], TODAY), Path(tmp))

    def test_photo_of_an_ended_deal_is_not_needed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            build.check_photos(build.prepare_deals([deal(image="img/d1.jpg", ended=True)], TODAY), Path(tmp))


class UnitLabelTest(unittest.TestCase):
    """개당 가격이 없는 상품(가방, 충전기)은 "단위가격" 대신 다른 이름표를 쓴다."""

    def page(self, deals=()):
        return build.render(SITE, build.prepare_deals(list(deals), TODAY), TODAY, False)

    def test_label_defaults_to_unit_price(self):
        self.assertIn("<dt>단위가격</dt>", self.page([deal()]))

    def test_given_label_replaces_the_unit_price_heading(self):
        page = self.page([deal(unit_label="정가보다", unit_price="29,700원 싸요")])
        self.assertIn("<dt>정가보다</dt><dd>29,700원 싸요</dd>", page)
        self.assertNotIn("<dt>단위가격</dt>", page)

    def test_label_markup_is_shown_as_text(self):
        page = self.page([deal(unit_label="<b>정가</b>")])
        self.assertNotIn("<b>정가</b>", page)


class KoreanDateTest(unittest.TestCase):
    def test_date_is_written_as_month_and_day(self):
        self.assertEqual(build.korean_date(dt.date(2027, 1, 4)), "1월 4일")


if __name__ == "__main__":
    unittest.main()
