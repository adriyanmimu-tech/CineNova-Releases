#!/usr/bin/env python3
"""
CineNova Global Edge Feed Generator (Zero-Cost Unlimited CDN via jsDelivr + GitHub Raw).
Generates compact pre-merged feeds/home.json, feeds/youtube.json, and feeds/catalogs.json
so CineNova Android Mobile & TV load Home + YouTube + Bangla in ~90-180ms without phone scraping!
"""
import html
import json
import os
import re
import time
import urllib.request

CHROME_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def http_get(url, headers=None, timeout=12):
    hdrs = {"User-Agent": CHROME_UA, "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def http_post_json(url, payload, headers=None, timeout=12):
    hdrs = {"User-Agent": CHROME_UA, "Content-Type": "application/json", "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def search_youtube(query, max_results=24, badge="YT"):
    items = []
    seen = set()
    try:
        raw = http_post_json(
            "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
            {
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20250301.00.00",
                        "hl": "en",
                        "gl": "BD",
                    }
                },
                "query": query,
            },
            headers={"Origin": "https://www.youtube.com", "Referer": "https://www.youtube.com/"},
        )
        root = json.loads(raw)
        sections = (
            root.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        for sec in sections:
            for entry in sec.get("itemSectionRenderer", {}).get("contents", []):
                vr = entry.get("videoRenderer")
                if not vr:
                    continue
                vid = (vr.get("videoId") or "").strip()
                if len(vid) != 11 or vid in seen:
                    continue
                title_runs = vr.get("title", {}).get("runs", [])
                title = "".join(r.get("text", "") for r in title_runs).strip()
                if not title:
                    continue
                dur = vr.get("lengthText", {}).get("simpleText", "").strip()
                # Skip tiny Shorts (< 1 min)
                if dur and dur.count(":") == 1:
                    parts = dur.split(":")
                    if parts[0].isdigit() and int(parts[0]) == 0:
                        continue
                channel_runs = vr.get("ownerText", {}).get("runs", [])
                channel = "".join(r.get("text", "") for r in channel_runs).strip() or "YouTube"
                views = vr.get("shortViewCountText", {}).get("simpleText", "").strip()
                yr_m = re.search(r"\b(202[0-9]|201[5-9])\b", title)
                yr = yr_m.group(1) if yr_m else "2026"
                seen.add(vid)
                items.append(
                    {
                        "id": f"yt_{vid}",
                        "title": title[:110],
                        "posterUrl": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "backdropUrl": f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
                        "mediaType": "MOVIE",
                        "source": "youtube",
                        "year": yr,
                        "rating": "",
                        "languageBadge": badge,
                        "qualityBadge": "HD",
                        "genres": ["YouTube", badge],
                        "country": channel[:50],
                        "viewCountText": views,
                        "detailPath": f"https://www.youtube.com/embed/{vid}",
                        "hasResource": True,
                    }
                )
                if len(items) >= max_results:
                    return items
    except Exception as e:
        print(f"YouTube query '{query}' error: {e}")
    return items


def fetch_myflixbd_bangla(max_items=30):
    items = []
    seen = set()
    try:
        page_html = http_get("https://myflixbd.to/", timeout=12)
        # Parse article/card links with poster + title
        card_re = re.compile(
            r'<a[^>]+href="(https?://myflixbd\.to/[^"]+)"[^>]*>.*?<img[^>]+(?:data-src|src)="([^"]+)"[^>]*>.*?(?:alt="([^"]+)"|class="[^"]*title[^"]*"[^>]*>([^<]+)<)',
            re.S | re.I,
        )
        for m in card_re.finditer(page_html):
            url = m.group(1).strip()
            if "/category/" in url or "/genre/" in url or "/tag/" in url or url in seen:
                continue
            poster = m.group(2).strip()
            title = html.unescape((m.group(3) or m.group(4) or "").strip())
            if not title or len(title) < 2 or not poster.startswith("http"):
                continue
            seen.add(url)
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", url.rstrip("/").split("/")[-1])[:48]
            yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
            is_series = "/tvshows/" in url or "/series/" in url or "season" in title.lower()
            items.append(
                {
                    "id": f"mfbd_{slug}",
                    "title": title[:110],
                    "posterUrl": poster,
                    "backdropUrl": poster,
                    "mediaType": "SERIES" if is_series else "MOVIE",
                    "source": "myflixbd",
                    "year": yr_m.group(1) if yr_m else "",
                    "languageBadge": "Bangla",
                    "qualityBadge": "HD",
                    "genres": ["Bangla"],
                    "detailPath": url,
                    "hasResource": True,
                }
            )
            if len(items) >= max_items:
                break
    except Exception as e:
        print(f"MyFlixBD fetch error: {e}")
    return items


def fetch_moviebox_home():
    banners, sections, trending = [], [], []
    hosts = ["https://h5-api.aoneroom.com", "https://moviebox.ph"]
    for host in hosts:
        try:
            raw = http_get(
                f"{host}/wefeed-h5api-bff/home",
                headers={"Referer": "https://movieboxhd.net/", "Accept": "application/json"},
                timeout=12,
            )
            root = json.loads(raw)
            data = root.get("data") or {}
            op_list = data.get("operatingList") or []
            if not op_list:
                continue

            def parse_sub(s, rank=None):
                sid = str(s.get("subjectId") or s.get("id") or "").strip()
                title = str(s.get("title") or "").strip()
                if not sid or not title:
                    return None
                cover = s.get("cover") or {}
                poster = cover.get("url") if isinstance(cover, dict) else str(cover or "")
                stills = s.get("stills") or {}
                backdrop = (stills.get("url") if isinstance(stills, dict) else str(stills or "")) or poster
                stype = int(s.get("subjectType") or 1)
                mtype = "SERIES" if stype == 2 else "MOVIE"
                rel = str(s.get("releaseDate") or "")
                yr = rel[:4] if len(rel) >= 4 and rel[:4].isdigit() else ""
                rating = str(s.get("imdbRatingValue") or "").strip()
                if rating in ("0", "0.0"):
                    rating = ""
                genres = [g.strip() for g in str(s.get("genre") or "").split(",") if g.strip()][:4]
                return {
                    "id": sid,
                    "title": title[:110],
                    "posterUrl": poster,
                    "backdropUrl": backdrop,
                    "mediaType": mtype,
                    "source": "moviebox",
                    "year": yr,
                    "rating": rating,
                    "genres": genres,
                    "country": str(s.get("countryName") or ""),
                    "releaseDate": rel,
                    "detailPath": str(s.get("detailPath") or ""),
                    "description": str(s.get("description") or "")[:240],
                    "hasResource": bool(s.get("hasResource", True)),
                    **({"rank": rank} if rank else {}),
                }

            for idx, op in enumerate(op_list):
                otype = str(op.get("type") or "").upper()
                if otype == "BANNER":
                    b_items = (op.get("banner") or {}).get("items") or []
                    for bi in b_items:
                        sub = bi.get("subject") or {}
                        parsed = parse_sub(sub)
                        if parsed:
                            img = (bi.get("image") or {}).get("url")
                            if img:
                                parsed["backdropUrl"] = img
                            banners.append(parsed)
                elif otype in ("SUBJECTS_MOVIE", "SUBJECTS_TV", "RANKING", "CUSTOM", ""):
                    subs = op.get("subjects") or []
                    if not subs:
                        continue
                    sec_title = str(op.get("title") or "").strip() or f"Featured {idx}"
                    low_t = sec_title.lower()
                    if any(bad in low_t for bad in ("18+", "adult", "erotic", "hot short", "short drama")):
                        continue
                    parsed_items = []
                    for r_i, sub in enumerate(subs[:18], 1):
                        p = parse_sub(sub, rank=r_i if "rank" in low_t or "top" in low_t else None)
                        if p:
                            parsed_items.append(p)
                    if len(parsed_items) >= 4:
                        if not trending and ("trend" in low_t or "hot" in low_t or "popular" in low_t):
                            trending = parsed_items[:16]
                        sections.append(
                            {
                                "id": f"mb_{op.get('id') or idx}",
                                "title": sec_title,
                                "items": parsed_items,
                                "isRanked": ("top" in low_t or "rank" in low_t),
                            }
                        )
            if banners or sections:
                if not trending and sections:
                    trending = sections[0]["items"][:16]
                # Guarantee 18 distinct pure-MovieBox hero banners so all 12 app banner slots stay
                # 100% MovieBox (never falling back to secondary-site items like Brother/Police Complaint).
                seen_banner_keys = set()
                curated_banners = []

                def banner_norm_key(title):
                    t = re.sub(r"\[[^\]]*\]|\([^\)]*\)", " ", str(title or "")).lower()
                    t = re.sub(r"\b(?:season|s)\s*\d+\b", " ", t)
                    return re.sub(r"[^a-z0-9]+", "", t)

                def add_banner_candidate(item, skip_cam=False):
                    if not item:
                        return
                    title = str(item.get("title") or "").strip()
                    if not title:
                        return
                    tl = title.lower()
                    if any(bad in tl for bad in ("join communities", "join moviebox", "install on tv")):
                        return
                    if skip_cam and any(cam in tl for cam in ("[cam]", "camrip", "hdts", "hdtc")):
                        return
                    if not (item.get("posterUrl") or item.get("backdropUrl")):
                        return
                    key = banner_norm_key(title) or str(item.get("id") or "")
                    if not key or key in seen_banner_keys:
                        return
                    seen_banner_keys.add(key)
                    curated_banners.append(item)

                # 1) Official MovieBox hero banners first (clean ones first, then any remaining)
                for bi in banners:
                    add_banner_candidate(bi, skip_cam=True)
                for bi in banners:
                    add_banner_candidate(bi, skip_cam=False)
                # 2) Top up to 18 pure MovieBox items from MovieBox Trending & Featured sections
                pool = list(trending)
                for sec in sections:
                    pool.extend(sec.get("items") or [])
                for cand in pool:
                    if len(curated_banners) >= 18:
                        break
                    if str(cand.get("source") or "").lower() == "moviebox":
                        add_banner_candidate(cand, skip_cam=True)
                banners = curated_banners
                break
        except Exception as e:
            print(f"MovieBox home error on {host}: {e}")
    return banners[:18], sections[:14], trending[:16]


def main():
    out_dir = os.environ.get("FEEDS_OUT_DIR", "feeds")
    os.makedirs(out_dir, exist_ok=True)
    now_ms = int(time.time() * 1000)

    # 1. YouTube Pre-Warmed Sub-Tabs
    yt_tabs = {
        "trending": search_youtube("new bangla natok song 2026", 24, "Trending"),
        "natok": search_youtube("bangla new natok 2026 full drama", 24, "Natok"),
        "music": search_youtube("bangla hindi hit song 2026 official video", 24, "Music"),
        "movies": search_youtube("full movie bangla hindi hd 2026", 24, "Movie"),
        "comedy": search_youtube("bangla funny comedy natok 2026", 24, "Comedy"),
    }
    with open(os.path.join(out_dir, "youtube.json"), "w", encoding="utf-8") as f:
        json.dump({"generatedAtMs": now_ms, "tabs": yt_tabs}, f, ensure_ascii=False, separators=(",", ":"))
    print("youtube.json counts:", {k: len(v) for k, v in yt_tabs.items()})

    # 2. Bangla Catalog + Home Feed
    bangla_items = fetch_myflixbd_bangla(30)
    with open(os.path.join(out_dir, "catalogs.json"), "w", encoding="utf-8") as f:
        json.dump({"generatedAtMs": now_ms, "tabs": {"bangla": bangla_items}}, f, ensure_ascii=False, separators=(",", ":"))
    print("catalogs.json bangla count:", len(bangla_items))

    banners, sections, trending = fetch_moviebox_home()
    if bangla_items:
        sections.insert(
            min(2, len(sections)),
            {"id": "edge_bangla_latest", "title": "Bangla Cinema & Web Series", "items": bangla_items[:16], "isRanked": False},
        )
    with open(os.path.join(out_dir, "home.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "generatedAtMs": now_ms,
                "banners": banners,
                "sections": sections,
                "trendingItems": trending,
            },
            f,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    print(f"home.json: banners={len(banners)}, sections={len(sections)}, trending={len(trending)}")


if __name__ == "__main__":
    main()
