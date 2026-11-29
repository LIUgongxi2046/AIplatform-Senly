#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送 Senly 产品功能说明书到微信公众号草稿箱
流程: access_token -> 上传87张内嵌图(uploadimg) -> 上传封面素材(add_material) -> draft/add
"""
import base64
import json
import os
import re
import sys
import time

import requests

APPID = os.environ["WECHAT_APP_ID"]
APPSECRET = os.environ["WECHAT_APP_SECRET"]
API = "https://api.weixin.qq.com"

DOC_TITLE = "Senly AI 中台产品功能说明书"
AUTHOR = "浩南"   # 接口作者字段限8字节（约2个汉字），全名放正文落款
URL_CACHE = "weixin_urlmap.json"

token_cache = {"token": None, "ts": 0}


def get_token(force=False):
    if token_cache["token"] and not force and time.time() - token_cache["ts"] < 6000:
        return token_cache["token"]
    r = requests.get(f"{API}/cgi-bin/token", params={
        "grant_type": "client_credential", "appid": APPID, "secret": APPSECRET,
    }, timeout=30).json()
    if "access_token" not in r:
        print("获取凭据失败，服务错误码", r.get("errcode"), file=sys.stderr)
        sys.exit(1)
    token_cache["token"] = r["access_token"]
    token_cache["ts"] = time.time()
    return r["access_token"]


def wx_post(path, token, **kwargs):
    r = requests.post(f"{API}{path}", params={"access_token": token},
                      timeout=120, **kwargs).json()
    if r.get("errcode") not in (None, 0):
        # token 过期重试一次
        if r.get("errcode") in (40001, 42001, 40014):
            t = get_token(force=True)
            return requests.post(f"{API}{path}", params={"access_token": t},
                                 timeout=120, **kwargs).json()
    return r


def strip_tags(html):
    t = re.sub(r"<[^>]+>", "", html)
    return re.sub(r"\s+", " ", t).strip()


def main():
    arts = json.load(open("weixin_articles.json", encoding="utf-8"))
    images = json.load(open("weixin_images.json"))
    token = get_token()
    print("access_token 获取成功")

    # ---- 1. 上传文章图片（带本地缓存，重跑不重复上传） ----
    try:
        url_map = {int(k): v for k, v in json.load(open(URL_CACHE)).items()}
    except (FileNotFoundError, ValueError):
        url_map = {}
    for i, img in enumerate(images):
        if img["idx"] in url_map:
            continue
        data = base64.b64decode(img["data"])
        fn = f"img_{img['idx']}.{img['ext']}"
        for attempt in range(3):
            r = requests.post(
                f"{API}/cgi-bin/media/uploadimg",
                params={"access_token": token},
                files={"media": (fn, data, f"image/{img['ext']}")},
                timeout=120,
            ).json()
            if "url" in r:
                url_map[img["idx"]] = r["url"]
                break
            if r.get("errcode") in (40001, 42001, 40014):
                token = get_token(force=True)
                continue
            print(f"图片 {img['idx']} 上传失败，服务错误码", r.get("errcode"), file=sys.stderr)
            time.sleep(1.5)
        else:
            print(f"图片 {img['idx']} 重试耗尽，中止", file=sys.stderr)
            sys.exit(1)
        if (i + 1) % 10 == 0:
            print(f"  已上传 {i+1}/{len(images)} 张图片")

    print(f"图片上传完成: {len(url_map)}/{len(images)}")
    json.dump(url_map, open(URL_CACHE, "w"))

    # ---- 2. 替换占位符 ----
    for a in arts:
        a["html"] = re.sub(
            r"%WXIMG(\d+)%",
            lambda m: url_map.get(int(m.group(1)), m.group(0)),
            a["html"])
        left = re.findall(r"%WXIMG\d+%", a["html"])
        if left:
            print(f"警告: {a['title']} 仍有未替换占位符 {left}", file=sys.stderr)
            sys.exit(1)

    # ---- 3. 封面素材（永久素材，取第一张架构图） ----
    cover = next((im for im in images if "架构" in im["alt"]), images[0])
    cover_data = base64.b64decode(cover["data"])
    r = wx_post("/cgi-bin/material/add_material", token,
                files={"media": (f"cover.{cover['ext']}", cover_data,
                                 f"image/{cover['ext']}")})
    if "media_id" not in r:
        print("封面上传失败，服务错误码", r.get("errcode"), file=sys.stderr)
        sys.exit(1)
    thumb_media_id = r["media_id"]
    print("封面上传成功")

    # ---- 4. 组装草稿 ----
    articles = []
    for i, a in enumerate(arts):
        title = DOC_TITLE if i == 0 else "Senly 说明书 · " + re.sub(
            r"^(\d+)", r"\1 ", a["title"])
        # digest 限 120 字节（UTF-8），按字节安全截断
        raw = strip_tags(a["html"])
        cut = raw.encode("utf-8")[:117].decode("utf-8", errors="ignore")
        digest = cut + "…"
        articles.append({
            "title": title[:64],
            "author": AUTHOR,
            "digest": digest,
            "content": a["html"],
            "thumb_media_id": thumb_media_id,
            "need_open_comment": 1,
            "only_fans_can_comment": 0,
        })

    # 关键：必须 ensure_ascii=False 手动序列化为 UTF-8 原文发送。
    # requests 的 json= 参数会用 \uXXXX 转义中文，微信原样入库导致草稿乱码。
    body = json.dumps({"articles": articles}, ensure_ascii=False).encode("utf-8")
    r = requests.post(f"{API}/cgi-bin/draft/add", params={"access_token": token},
                      data=body,
                      headers={"Content-Type": "application/json"}, timeout=120).json()
    if "media_id" not in r:
        print("新建草稿失败，服务错误码", r.get("errcode"), file=sys.stderr)
        sys.exit(1)
    print("草稿创建成功")


if __name__ == "__main__":
    def report_failure(kind, error, traceback):
        if isinstance(error, requests.RequestException):
            print("微信服务请求失败", kind.__name__, file=sys.stderr)
        else:
            sys.__excepthook__(kind, error, traceback)

    sys.excepthook = report_failure
    main()
