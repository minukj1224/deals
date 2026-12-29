#!/usr/bin/env python3
"""특가 모음 페이지를 만든다.

    python3 build.py             data/deals.json 으로 docs/index.html 을 만든다
    python3 build.py --preview   data/deals.example.json 으로 _preview/index.html 을 만든다

규칙에 어긋나는 자료가 있으면 페이지를 만들지 않고 이유를 알려 준다.
"""

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from string import Template
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
KST = dt.timezone(dt.timedelta(hours=9))

COUPANG_HOSTS = ("coupang.com", "coupa.ng", "coupangcdn.com")
YOUTUBE_HOSTS = ("youtube.com", "youtu.be")
DISCLOSURE_PARTS = ("쿠팡 파트너스 활동의 일환", "수수료를 제공받습니다")
REQUIRED = ("id", "title", "verdict", "price", "unit_price", "compare", "reason", "checked", "link")
STAMPS = {
    "buy": '<p class="stamp stamp-buy">사세요</p>',
    "wait": '<p class="stamp stamp-wait">기다리<br>세요</p>',
}
ENDED_SHOWN = 20
EMBED_TAGS = {"a", "img", "iframe", "script", "div", "span", "p", "br"}
PHOTO_PATH = re.compile(r"img/[\w\-]+\.(jpg|jpeg|png)")
BANNER_CALL = re.compile(r"new PartnersCoupang\.G\(\{[^<>()]*\}\);?")


class BuildError(Exception):
    """자료가 규칙에 어긋나서 페이지를 만들 수 없을 때."""


def _host_ok(url, hosts):
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in hosts)


def coupang_url_ok(url):
    """쿠팡이 주는 https 주소인지."""
    return _host_ok(url, COUPANG_HOSTS)


def check_embed(code):
    """쿠팡 파트너스가 준 코드만 페이지에 들어가게 한다."""
    for tag in re.findall(r"</?\s*([a-zA-Z][a-zA-Z0-9]*)", code):
        if tag.lower() not in EMBED_TAGS:
            raise BuildError(f"코드에 쓸 수 없는 태그가 있어요: <{tag}>")
    if re.search(r"\son\w+\s*=", code, re.I):
        raise BuildError("코드에 클릭 같은 동작을 가로채는 속성이 있어요.")
    if re.search(r"\b(srcdoc|style)\s*=", code, re.I):
        raise BuildError("코드에 쓸 수 없는 속성(srcdoc, style)이 있어요.")
    for url in re.findall(r"""\b(?:src|href)\s*=\s*["']?([^"'\s>]+)""", code, re.I):
        if url.startswith("//"):
            url = "https:" + url
        if not coupang_url_ok(url):
            raise BuildError(f"코드에 쿠팡이 아닌 주소가 있어요: {url}")
    scripts = re.findall(r"<script\b[^>]*>(.*?)</script\s*>", code, re.I | re.S)
    if len(scripts) != len(re.findall(r"<script\b", code, re.I)):
        raise BuildError("코드의 script 태그가 닫히지 않았어요.")
    for body in scripts:
        if body.strip() and not BANNER_CALL.fullmatch(body.strip()):
            raise BuildError("코드에 쿠팡 배너 호출이 아닌 스크립트가 있어요.")


def _date(value, field, deal_id):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BuildError(f"{deal_id}: {field} 날짜는 2026-12-29 같은 모양이어야 해요.") from None


def prepare_deals(raw, today):
    """자료를 검사하고, 끝난 특가에 표시를 하고, 최근에 확인한 순서로 돌려준다.

    번호(no)는 쇼츠에서 "몇 번"이라고 부르는 이름이라 한 번 쓰면 다시 쓰지 않는다.
    그래서 끝난 특가도 자료에서 지우지 않고 남겨 둔다.
    """
    seen = set()
    numbers = set()
    kept = []
    for item in raw:
        deal_id = str(item.get("id") or "(id 없음)")
        for field in REQUIRED:
            if not str(item.get(field) or "").strip():
                raise BuildError(f"{deal_id}: {field} 항목이 비어 있어요.")
        if deal_id in seen:
            raise BuildError(f"{deal_id}: 같은 id가 두 번 나와요.")
        seen.add(deal_id)
        number = item.get("no")
        if type(number) is not int or number < 1:
            raise BuildError(f"{deal_id}: no는 1 이상의 숫자여야 해요.")
        if number in numbers:
            raise BuildError(f"{deal_id}: {number}번은 이미 쓴 번호예요.")
        numbers.add(number)
        if item["verdict"] not in STAMPS:
            raise BuildError(f"{deal_id}: verdict는 buy 또는 wait여야 해요.")
        if not coupang_url_ok(item["link"]):
            raise BuildError(f"{deal_id}: link가 쿠팡 주소가 아니에요.")
        if item.get("short_url") and not _host_ok(item["short_url"], YOUTUBE_HOSTS):
            raise BuildError(f"{deal_id}: short_url이 유튜브 주소가 아니에요.")
        if item.get("embed"):
            try:
                check_embed(item["embed"])
            except BuildError as problem:
                raise BuildError(f"{deal_id}: {problem}") from None
        if item.get("image") and not PHOTO_PATH.fullmatch(str(item["image"])):
            raise BuildError(f"{deal_id}: image는 docs/img 폴더의 jpg나 png 파일이어야 해요(예: img/002.jpg).")
        deal = dict(item)
        deal["checked_date"] = _date(item["checked"], "checked", deal_id)
        deal["ends_date"] = _date(item["ends"], "ends", deal_id) if item.get("ends") else None
        deal["is_ended"] = bool(item.get("ended")) or bool(deal["ends_date"] and deal["ends_date"] < today)
        kept.append(deal)
    kept.sort(key=lambda d: d["checked_date"], reverse=True)
    return kept


def check_photos(deals, docs):
    """올라가 있는 특가의 상품 사진 파일이 docs 폴더에 실제로 있는지 본다."""
    for deal in deals:
        if deal.get("image") and not deal["is_ended"] and not (Path(docs) / deal["image"]).is_file():
            raise BuildError(f"{deal['id']}: 상품 사진 파일이 없어요: {deal['image']}")


def korean_date(day):
    return f"{day.month}월 {day.day}일"


def _text(value):
    return html.escape(str(value), quote=True)


def _price(value):
    match = re.fullmatch(r"(.+?)(원)", str(value).strip())
    if match:
        return f"{_text(match.group(1))}<small>{match.group(2)}</small>"
    return _text(value)


def _tag(deal, lead, preview):
    cls = "tag is-lead" if lead else "tag"
    ends = deal["ends_date"]
    ends_attr = f' data-ends="{ends.isoformat()}"' if ends else ""
    meta = f"{korean_date(deal['checked_date'])}에 확인한 가격이에요."
    if ends:
        meta += f" {korean_date(ends)}까지인 특가예요."
    meta += " 가격은 바뀔 수 있어요."

    if preview:
        embed = '<div class="embed is-placeholder">쿠팡이 보여 주는 상품 사진 자리</div>'
        href = "#"
    else:
        href = _text(deal["link"])
        if deal.get("image"):
            embed = (
                f'<a class="photo" href="{href}" target="_blank" rel="sponsored noopener" referrerpolicy="unsafe-url">'
                f'<img src="{_text(deal["image"])}" alt="{_text(deal["title"])}" loading="lazy"></a>'
            )
        else:
            embed = f'<div class="embed">{deal["embed"]}</div>' if deal.get("embed") else ""
    short = ""
    if deal.get("short_url"):
        short = (
            f'<p class="more"><a href="{_text(deal["short_url"])}" target="_blank" rel="noopener">'
            "이 특가를 다룬 쇼츠 보기</a></p>"
        )
    return f"""<article class="{cls}" id="no-{deal['no']}"{ends_attr}>
{STAMPS[deal['verdict']]}
<p class="no">{deal['no']}번</p>
<h3>{_text(deal['title'])}</h3>
<p class="price">{_price(deal['price'])}</p>
<dl class="unit"><dt>{_text(deal.get('unit_label') or '단위가격')}</dt><dd>{_text(deal['unit_price'])}</dd></dl>
<p class="compare">{_text(deal['compare'])}</p>
<p class="reason">{_text(deal['reason'])}</p>
{embed}
<a class="go" href="{href}" target="_blank" rel="sponsored noopener" referrerpolicy="unsafe-url">쿠팡에서 가격 보기</a>
<p class="meta">{meta}</p>
{short}
</article>"""


def _list_section(key, heading, deals, empty_text, preview, lead_first):
    tags = "\n".join(_tag(d, lead_first and i == 0, preview) for i, d in enumerate(deals))
    hidden = " hidden" if deals else ""
    return f"""<section data-list="{key}">
<h2>{heading}</h2>
{tags}
<p class="empty"{hidden}>{empty_text}</p>
</section>"""


def _ended_section(live, ended):
    """끝난 특가를 번호와 함께 남긴다. 쇼츠를 늦게 본 사람이 번호를 찾을 수 있게."""
    lines = [
        f"<li><b>{d['no']}번</b> {_text(d['title'])}: 끝났어요.</li>"
        for d in sorted(ended, key=lambda d: d["no"], reverse=True)[:ENDED_SHOWN]
    ]
    waiting = [
        f'<li data-for="no-{d["no"]}" hidden><b>{d["no"]}번</b> {_text(d["title"])}: 끝났어요.</li>'
        for d in live
        if d["ends_date"]
    ]
    if not lines and not waiting:
        return ""
    hidden = "" if lines else " hidden"
    return f"""<section data-ended{hidden}>
<h2>끝난 특가</h2>
<ul class="ended">
{chr(10).join(lines + waiting)}
</ul>
</section>"""


def _more_section(site, preview):
    banner = site.get("banner") or ""
    link = site.get("deals_link") or ""
    if banner:
        check_embed(banner)
    if link and not coupang_url_ok(link):
        raise BuildError("site.json: deals_link가 쿠팡 주소가 아니에요.")
    if preview:
        body = '<div class="embed is-placeholder">쿠팡이 골라 보여 주는 상품 배너 자리</div>'
        button = f'<a class="go go-line" href="#">{_text(site["deals_link_label"])}</a>'
    else:
        if not banner and not link:
            return ""
        body = f'<div class="embed">{banner}</div>' if banner else ""
        button = ""
        if link:
            button = (
                f'<a class="go go-line" href="{_text(link)}" target="_blank" rel="sponsored noopener" '
                f'referrerpolicy="unsafe-url">{_text(site["deals_link_label"])}</a>'
            )
    return f"""<section>
<h2>다른 상품 더 보기</h2>
<p class="note">쿠팡이 골라 보여 주는 상품이에요. 여기 상품은 따로 계산해 보지 않았어요.</p>
{body}
{button}
</section>"""


def render(site, deals, today, preview=False):
    """검사를 마친 자료로 페이지 HTML을 만든다."""
    disclosure = site.get("disclosure") or ""
    if not all(part in disclosure for part in DISCLOSURE_PARTS):
        raise BuildError("site.json: 쿠팡 파트너스 수수료 문구가 빠졌어요.")
    if not preview and any(d.get("sample") for d in deals):
        raise BuildError("예시 상품(sample)은 실제 페이지에 올릴 수 없어요.")
    channel_url = site.get("channel_url") or ""
    if channel_url and not _host_ok(channel_url, YOUTUBE_HOSTS):
        raise BuildError("site.json: channel_url이 유튜브 주소가 아니에요.")

    live = [d for d in deals if not d["is_ended"]]
    ended = [d for d in deals if d["is_ended"]]
    shorts = [d for d in live if d.get("from_short")]
    week = [d for d in live if not d.get("from_short")]
    sections = [
        _list_section(
            "shorts",
            "쇼츠에 나온 특가",
            shorts,
            "아직 올린 특가가 없어요. 쇼츠에서 다룬 특가를 계산해서 곧 올릴게요.",
            preview,
            lead_first=True,
        )
    ]
    if week:
        sections.append(
            _list_section("week", "이번 주 특가", week, "지금은 올라온 특가가 없어요.", preview, lead_first=False)
        )
    sections.append(_ended_section(live, ended))
    sections.append(_more_section(site, preview))

    channel = ""
    if channel_url:
        channel = (
            f'<p>쇼츠는 유튜브 <a href="{_text(channel_url)}" target="_blank" rel="noopener">'
            f'{_text(site.get("channel_name") or "채널")}</a> 채널에서 볼 수 있어요.</p>'
        )
    preview_notice = '<p class="preview"><span>미리보기입니다. 상품과 가격은 예시예요.</span></p>' if preview else ""
    return PAGE.substitute(
        name=_text(site["name"]),
        intro=_text(site["intro"]),
        disclosure=_text(disclosure),
        preview_notice=preview_notice,
        asof=f"{korean_date(today)}에 마지막으로 고쳤어요.",
        sections="\n".join(s for s in sections if s),
        channel=channel,
    )


PAGE = Template("""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$name</title>
<meta name="description" content="$intro">
<meta property="og:title" content="$name">
<meta property="og:description" content="$intro">
<meta name="theme-color" content="#000000">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect x='2' y='2' width='28' height='28' rx='4' fill='%23FFDD00' stroke='%23000' stroke-width='3'/%3E%3Ccircle cx='16' cy='16' r='7' fill='none' stroke='%23D7261E' stroke-width='3'/%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Do+Hyeon&family=Gothic+A1:wght@400;500;700&display=swap">
<style>
:root{
  color-scheme:light;
  --ink:#000;
  --paper:#fff;
  --shelf:#ECEEF1;
  --label:#FFDD00;
  --stamp:#D7261E;
  --mute:#474C55;
  --display:"Do Hyeon","Apple SD Gothic Neo","Malgun Gothic",sans-serif;
  --body:"Gothic A1","Apple SD Gothic Neo","Malgun Gothic",sans-serif;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--shelf);color:var(--ink);font-family:var(--body);font-size:16px;line-height:1.6;word-break:keep-all;overflow-wrap:anywhere}
a{color:inherit}
a:focus-visible{outline:3px solid var(--stamp);outline-offset:3px}
.wrap{max-width:480px;margin:0 auto;padding:0 16px}

.notice{margin:0;background:var(--ink);color:#fff;font-size:13px;line-height:1.5}
.notice span,.preview span{display:block;max-width:480px;margin:0 auto;padding:10px 16px}
.preview{margin:0;background:var(--paper);border-bottom:2px dashed var(--ink);font-size:13px;line-height:1.5}

.mast{padding-top:28px}
.mast h1{margin:0 0 10px;font-family:var(--display);font-weight:400;font-size:clamp(40px,13vw,58px);line-height:1.05}
.mast p{margin:0;font-size:15px}
.mast .asof{margin-top:4px;font-size:13px;color:var(--mute)}

section{margin-top:36px}
h2{margin:0 0 16px;padding-bottom:8px;border-bottom:4px solid var(--ink);font-family:var(--display);font-weight:400;font-size:26px;line-height:1.2}
.note,.empty{margin:0 0 14px;font-size:15px}

.tag{position:relative;margin:0 0 18px;padding:18px 16px 16px;background:var(--paper);border:3px solid var(--ink);border-radius:6px}
.tag.is-lead{background:var(--label)}
.tag[hidden]{display:none}
.tag:target{outline:4px solid var(--stamp);outline-offset:3px}
.no{display:inline-block;margin:0 0 10px;padding:4px 10px 3px;background:var(--ink);color:#fff;font-family:var(--display);font-size:20px;line-height:1.1}
.tag.is-lead .no{font-size:26px}
.tag h3{margin:0 86px 8px 0;font-size:17px;font-weight:700;line-height:1.4}
.tag.is-lead h3{margin-right:108px}
.price{margin:0 0 12px;font-family:var(--display);font-size:44px;line-height:1}
.tag.is-lead .price{font-size:66px}
.price small{margin-left:2px;font-size:.45em}
.unit{display:inline-flex;margin:0 0 12px;border:2px solid var(--ink);background:var(--paper);font-size:15px;line-height:1.5}
.unit dt{padding:3px 8px;background:var(--ink);color:#fff;font-weight:500}
.unit dd{margin:0;padding:3px 10px;font-weight:700}
.compare{margin:0 0 2px;font-size:15px}
.reason{margin:0 0 14px;font-size:15px;font-weight:700}
.meta{margin:10px 0 0;font-size:13px}
.more{margin:6px 0 0;font-size:13px}

.stamp{position:absolute;top:12px;right:12px;display:grid;place-items:center;width:74px;height:74px;margin:0;border:3px solid currentColor;border-radius:50%;color:var(--stamp);font-family:var(--display);font-size:22px;line-height:1.05;text-align:center;transform:rotate(-11deg)}
.stamp::before{content:"";position:absolute;inset:4px;border:1.5px solid currentColor;border-radius:50%}
.stamp-wait{color:var(--ink);font-size:19px}
.tag.is-lead .stamp{width:96px;height:96px;font-size:30px;animation:thunk .42s cubic-bezier(.2,.9,.3,1) .35s both}
.tag.is-lead .stamp-wait{font-size:25px}
@keyframes thunk{
  0%{opacity:0;transform:rotate(-11deg) scale(1.8)}
  55%{opacity:1;transform:rotate(-11deg) scale(.94)}
  100%{opacity:1;transform:rotate(-11deg) scale(1)}
}
@media (prefers-reduced-motion:reduce){.tag.is-lead .stamp{animation:none}}

.embed{margin:0 0 14px}
.embed img{max-width:100%;height:auto}
.photo{display:block;width:150px;margin:0 0 14px;border:2px solid var(--ink);border-radius:4px;background:#fff;overflow:hidden}
.photo img{display:block;width:100%;height:auto}
.embed iframe{max-width:100%;border:0}
.embed.is-placeholder{padding:22px 12px;border:2px dashed var(--mute);border-radius:4px;background:rgba(255,255,255,.55);color:var(--mute);font-size:13px;text-align:center}

.go{display:block;padding:15px 12px;background:var(--ink);border:3px solid var(--ink);border-radius:4px;color:#fff;font-family:var(--display);font-size:20px;line-height:1;text-align:center;text-decoration:none}
.go:hover{background:var(--stamp);border-color:var(--stamp)}
.go-line{background:var(--paper);color:var(--ink)}
.go-line:hover{background:var(--ink);border-color:var(--ink);color:#fff}

.rules{margin:0;padding:0;list-style:none;font-size:15px}
.rules li{position:relative;margin:0 0 8px;padding-left:18px}
.rules li::before{content:"";position:absolute;left:0;top:.6em;width:8px;height:8px;background:var(--ink)}

.ended{margin:0;padding:0;list-style:none;font-size:15px}
.ended li{margin:0 0 6px;color:var(--mute)}
.ended b{font-family:var(--display);font-weight:400;color:var(--ink);margin-right:4px}

.foot{margin-top:40px;padding-top:16px;padding-bottom:40px;font-size:13px}
.foot p{margin:0 0 6px}
</style>
</head>
<body>
<p class="notice"><span>$disclosure</span></p>
$preview_notice
<header class="wrap mast">
<h1>$name</h1>
<p>$intro</p>
<p class="asof">$asof</p>
</header>
<main class="wrap">
$sections
<section>
<h2>이렇게 판정해요</h2>
<ul class="rules">
<li>표시된 할인율은 보지 않아요. 기준 가격을 어떻게 잡느냐에 따라 달라져서요.</li>
<li>개당, 100g당 가격으로 바꿔서 비슷한 상품 두세 개와 비교해요.</li>
<li>뚜렷하게 쌀 때만 사세요 도장을 찍고, 아니면 기다리세요 도장을 찍어요.</li>
</ul>
</section>
</main>
<footer class="wrap foot">
<p>직접 써 본 후기가 아니라 가격을 계산해 본 결과예요. 가격과 재고는 언제든 바뀔 수 있어요.</p>
<p>$disclosure</p>
$channel
</footer>
<script>
(function(){
  var today=new Date(Date.now()+9*3600*1000).toISOString().slice(0,10);
  var lists=document.querySelectorAll('[data-list]');
  for(var i=0;i<lists.length;i++){
    var tags=lists[i].querySelectorAll('.tag'),live=[];
    for(var j=0;j<tags.length;j++){
      var ends=tags[j].getAttribute('data-ends');
      if(ends&&ends<today){
        tags[j].hidden=true;tags[j].classList.remove('is-lead');
        var line=document.querySelector('[data-for="'+tags[j].id+'"]');
        if(line){line.hidden=false;document.querySelector('[data-ended]').hidden=false;}
      }
      else live.push(tags[j]);
    }
    if(lists[i].getAttribute('data-list')==='shorts'&&live.length&&!lists[i].querySelector('.tag.is-lead')){
      live[0].classList.add('is-lead');
    }
    var empty=lists[i].querySelector('.empty');
    if(empty&&!live.length)empty.hidden=false;
  }
})();
</script>
</body>
</html>
""")


def main(argv=None):
    parser = argparse.ArgumentParser(description="특가 모음 페이지 만들기")
    parser.add_argument("--preview", action="store_true", help="예시 자료로 미리보기를 만든다")
    parser.add_argument("--today", help="오늘 날짜를 직접 정한다(예: 2026-12-29)")
    args = parser.parse_args(argv)

    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(KST).date()
    source = "deals.example.json" if args.preview else "deals.json"
    out = ROOT / ("_preview" if args.preview else "docs") / "index.html"
    try:
        site = json.loads((ROOT / "data" / "site.json").read_text("utf-8"))
        raw = json.loads((ROOT / "data" / source).read_text("utf-8"))["deals"]
        deals = prepare_deals(raw, today)
        if not args.preview:
            check_photos(deals, out.parent)
        page = render(site, deals, today, args.preview)
    except BuildError as problem:
        print(f"만들지 못했어요: {problem}", file=sys.stderr)
        return 1
    out.parent.mkdir(exist_ok=True)
    out.write_text(page, "utf-8")
    live = sum(1 for d in deals if not d["is_ended"])
    print(f"{out.relative_to(ROOT)} 을 만들었어요. 올라간 특가 {live}개, 끝난 특가 {len(deals) - live}개.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
