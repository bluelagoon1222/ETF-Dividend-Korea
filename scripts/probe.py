#!/usr/bin/env python3
"""
Access probe for ETF-Dividend-Korea.
Checks whether GitHub Actions (US runners) can reach each data source and keeps
a short raw excerpt of every response, so a failure can be diagnosed from
probe/result.json without re-running anything. No API keys needed.
"""
import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "probe" / "result.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()
results = []


def record(name, ok, **kw):
    kw.update({"name": name, "ok": ok})
    results.append(kw)
    print(("OK   " if ok else "FAIL ") + name, {k: v for k, v in kw.items() if k != "raw"})


def seibro():
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    for label, url in (("seibro_home", "https://seibro.or.kr/"),
                       ("seibro_page", "https://seibro.or.kr/websquare/control.jsp?"
                                       "w2xPath=/IPORTAL/user/etf/BIP_CNTS06030V.xml&menuNo=179")):
        t = time.time()
        try:
            r = s.get(url, timeout=30)
            record(label, r.status_code == 200, status=r.status_code, sec=round(time.time() - t, 2),
                   final_url=r.url, bytes=len(r.content), cookies=sorted(s.cookies.keys()),
                   raw=r.content[:700].decode("utf-8", "replace"))
        except Exception as e:
            record(label, False, error=str(e)[:300])
            return
    page = "https://seibro.or.kr/websquare/control.jsp?w2xPath=/IPORTAL/user/etf/BIP_CNTS06030V.xml&menuNo=179"
    api = "https://seibro.or.kr/websquare/engine/proworks/callServletService.jsp"
    hdr = {"Content-Type": "application/xml; charset=UTF-8", "Referer": page,
           "Origin": "https://seibro.or.kr"}

    def body(action, start, end, fr, to):
        return ('<reqParam action="%s" task="ksd.safe.bip.cnts.etf.process.EtfExerInfoPTask">'
                '<MENU_NO value="179"/><CMM_BTN_ABBR_NM value=""/>'
                '<W2XPATH value="/IPORTAL/user/etf/BIP_CNTS06030V.xml"/>'
                '<etf_sort_level_cd value="0"/><etf_big_sort_cd value=""/>'
                '<START_PAGE value="%d"/><END_PAGE value="%d"/>'
                '<etf_sort_cd value=""/><isin value=""/><mngco_custno value=""/>'
                '<RGT_RSN_DTAIL_SORT_CD value=""/>'
                '<fromRGT_STD_DT value="%s"/><toRGT_STD_DT value="%s"/></reqParam>'
                % (action, start, end, fr.strftime("%Y%m%d"), to.strftime("%Y%m%d")))

    windows = {
        "build": (TODAY - dt.timedelta(days=400), TODAY + dt.timedelta(days=60)),
        "y1": (TODAY - dt.timedelta(days=365), TODAY),
        "m3": (TODAY - dt.timedelta(days=90), TODAY),
    }
    for wname, (fr, to) in windows.items():
        for action, label in (("exerInfoDtramtPayStatPlistCnt", "count"),
                              ("exerInfoDtramtPayStatPlist", "list30")):
            t = time.time()
            name = f"seibro_{label}_{wname}"
            try:
                r = s.post(api, data=body(action, 1, 30, fr, to).encode("utf-8"), headers=hdr, timeout=90)
                txt = r.content.decode("utf-8", "replace")
                rows = len(re.findall(r"<result>", txt))
                cnt = re.search(r'LIST_CNT value="(\d+)"', txt)
                record(name, r.status_code == 200 and (cnt is not None or rows > 1),
                       status=r.status_code, sec=round(time.time() - t, 2), rows=rows,
                       list_cnt=int(cnt.group(1)) if cnt else None, bytes=len(r.content),
                       ctype=r.headers.get("Content-Type"), raw=txt[:900])
            except Exception as e:
                record(name, False, error=str(e)[:300])
            time.sleep(1)


def funetf():
    for isin in ("KR7069500007", "KR7102110004"):
        url = "https://www.funetf.co.kr/api/public/product/view/divBasic?itemId=" + isin
        t = time.time()
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Referer": "https://www.funetf.co.kr/"}, timeout=30)
            raw = r.content[:700].decode("utf-8", "replace")
            try:
                j = r.json()
            except ValueError:
                j = {}
            lst = j.get("list") or []
            record("funetf_divBasic_" + isin, r.status_code == 200 and bool(lst), status=r.status_code,
                   sec=round(time.time() - t, 2), rows=len(lst),
                   with_tax=sum(1 for x in lst if x.get("taxDivAmt") is not None), raw=raw)
        except Exception as e:
            record("funetf_divBasic_" + isin, False, error=str(e)[:300])
        time.sleep(1)


def naver():
    url = "https://finance.naver.com/api/sise/etfItemList.nhn"
    t = time.time()
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
        j = r.json()
        items = j.get("result", {}).get("etfItemList", [])
        record("naver_etf_list", r.status_code == 200 and bool(items), status=r.status_code,
               sec=round(time.time() - t, 2), rows=len(items),
               raw=json.dumps(items[:1], ensure_ascii=False)[:400])
    except Exception as e:
        record("naver_etf_list", False, error=str(e)[:300])


def official():
    """Reachability of official/keyed routes from the runner (no key sent: we only
    want to see whether the service answers with its own 'no key' message)."""
    targets = (
        ("seibro_openplatform_home", "https://openplatform.seibro.or.kr/"),
        ("seibro_openapi_nokey", "https://seibro.or.kr/OpenPlatform/callOpenAPI.jsp?key=&apiId=getDivInfo&params="),
        ("datagokr_ksd_corp_getDivInfo_nokey", "https://apis.data.go.kr/B552481/CorpSvc/getDivInfo?numOfRows=1&pageNo=1"),
        ("datagokr_fsc_etf_price_nokey",
         "https://apis.data.go.kr/1160100/service/GetSecuritiesProductInfoService/getETFPriceInfo?numOfRows=1&pageNo=1&resultType=json"),
        ("krx_openapi_home", "https://openapi.krx.co.kr/contents/OPP/MAIN/main/index.cmd"),
        ("krx_openapi_etf_nokey", "https://data-dbg.krx.co.kr/svc/apis/etp/etf_bydd_trd?basDd=20261215"),
        ("kind_etf_dist_doc", "https://kind.krx.co.kr/external/2026/04/28/001484/20260428003174/68659.htm"),
        ("opendart_nokey", "https://opendart.fss.or.kr/api/list.json?crtfc_key="),
    )
    for name, url in targets:
        t = time.time()
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
            enc = r.encoding or "utf-8"
            if "kind.krx" in url:
                enc = r.apparent_encoding or "euc-kr"
            record(name, r.status_code < 500, status=r.status_code, sec=round(time.time() - t, 2),
                   final_url=r.url, bytes=len(r.content), ctype=r.headers.get("Content-Type"),
                   raw=r.content[:2500].decode(enc, "replace"))
        except Exception as e:
            record(name, False, error=str(e)[:300])
        time.sleep(0.5)


def kind():
    """KRX KIND (official disclosure system): ETF distribution disclosures."""
    import html as _html
    sdir = OUT.parent
    doc = "https://kind.krx.co.kr/external/2026/04/28/001484/20260428003174/68659.htm"
    try:
        r = requests.get(doc, headers={"User-Agent": UA}, timeout=30)
        txt = r.content.decode("utf-8", "replace")
        txt = re.sub(r"<(br|/tr|/p|/div)[^>]*>", "\n", txt)
        txt = re.sub(r"</t[dh]>", " | ", txt)
        txt = _html.unescape(re.sub(r"<[^>]+>", "", txt))
        txt = re.sub(r"[ \t]+", " ", txt)
        txt = re.sub(r"\n\s*\n+", "\n", txt)
        (sdir / "kind_doc_sample.txt").write_text(txt[:30000], encoding="utf-8")
        record("kind_doc_text", True, status=r.status_code, chars=len(txt))
    except Exception as e:
        record("kind_doc_text", False, error=str(e)[:300])
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    main = "https://kind.krx.co.kr/disclosure/details.do?method=searchDetailsMain"
    try:
        r0 = s.get(main, timeout=30)
        record("kind_search_main", r0.status_code == 200, status=r0.status_code, cookies=sorted(s.cookies.keys()))
    except Exception as e:
        record("kind_search_main", False, error=str(e)[:300])
    fr_d, to_d = TODAY - dt.timedelta(days=31), TODAY
    base = {"method": "searchDetailsSub", "currentPageSize": "100", "pageIndex": "1",
            "orderMode": "1", "orderStat": "D", "forward": "details_sub",
            "disclosureType01": "", "disclosureType02": "", "disclosureType03": "",
            "disclosureType04": "", "disclosureType05": "", "disclosureType06": "",
            "disclosureType07": "", "disclosureType08": "", "disclosureType09": "",
            "disclosureType10": "", "disclosureType11": "", "disclosureType13": "",
            "disclosureType14": "", "disclosureType20": "", "pDisclosureType01": "",
            "searchCodeType": "", "repIsuSrtCd": "", "allRepIsuSrtCd": "", "oldSearchCorpName": "",
            "searchCorpName": "", "business": "", "marketType": "", "settlementMonth": "",
            "reportNm": "ETF이익금분배", "fromDate": fr_d.isoformat(), "toDate": to_d.isoformat()}
    hdr = {"Referer": main, "X-Requested-With": "XMLHttpRequest",
           "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
    for label, extra in (("kind_search_full", {}), ("kind_search_nomkt", {"marketType": "", "reportNm": "이익금분배"})):
        try:
            r = s.post("https://kind.krx.co.kr/disclosure/details.do", data={**base, **extra}, headers=hdr, timeout=30)
            txt = r.content.decode("utf-8", "replace")
            (sdir / f"{label}.html").write_text(txt[:60000], encoding="utf-8")
            record(label, r.status_code == 200 and "페이지 오류" not in txt, status=r.status_code, bytes=len(r.content),
                   hits=len(re.findall(r"이익금분배", txt)),
                   acptno=re.findall(r"openDisclsViewer\('(\d+)'", txt)[:5])
        except Exception as e:
            record(label, False, error=str(e)[:300])
        time.sleep(1)

if __name__ == "__main__":
    seibro()
    funetf()
    naver()
    official()
    kind()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"run_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                               "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT)
