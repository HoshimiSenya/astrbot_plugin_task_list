"""把渲染好的图片上传到 QQ 素材库，拿到 qqbot-media:// 引用。

为什么需要这一步：QQ 官方机器人直接发图片附件时，客户端显示的是缩略图，很小；
而 markdown 里的 ![说明 #宽px #高px](url) 可以按指定尺寸内联展示，大得多。

素材上传是 QQ 的三步流程（见官方「素材管理」文档）：
1. POST /v2/media-images/prepare  申请上传，拿预签名 URL
2. PUT  <presigned_url>           直传图片二进制
3. POST /v2/media-images/complete 完成上传，拿 qqbot-media:// 引用

平台限制：单张 10MB、单机器人 100 张、引用 90 天滑动有效。
所以这里按图片内容 MD5 做缓存——同一张图只传一次，反复引用同一个引用链接。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import urllib.request
from pathlib import Path
from typing import Any

# QQ 素材库单张上限 10MB。
MAX_IMAGE_BYTES = 10 * 1024 * 1024

# 素材库单机器人上限 100 张。为了永远不撞上限，每次上传新图后清理旧图，
# 只保留最近几张（当前这张 + 少量回退余量，内容回跳时还能命中缓存）。
KEEP_IMAGES = 3

# 本插件上传的文件名前缀。清理时靠它把「自己传的」和「别的插件传的」区分开，
# 绝不能误删别的插件的素材。
PLUGIN_FILE_PREFIX = "task_list_"

# 翻页查询的防御性上限，避免接口异常时死循环。
MAX_LIST_PAGES = 10

# 缓存多久。平台是 90 天滑动过期，这里取 80 天，留出安全余量。
CACHE_TTL_SECONDS = 80 * 24 * 3600

_UPLOAD_TIMEOUT = 60

_logger = logging.getLogger(__name__)
_LOG = "[任务列表]"


def _put_presigned(url: str, data: bytes) -> str:
    """把图片二进制 PUT 到预签名地址，返回响应头里的 ETag（即文件 MD5）。

    用 urllib 而不是 aiohttp：这是一次性 PUT，没必要为此引入依赖。
    调用方会把它丢进线程池，避免阻塞事件循环。
    """

    request = urllib.request.Request(url, data=data, method="PUT")
    # Content-Type 必须和 prepare 时声明的一致，否则 COS 直接 403。
    request.add_header("Content-Type", "image/png")
    with urllib.request.urlopen(request, timeout=_UPLOAD_TIMEOUT) as response:
        etag = response.headers.get("ETag", "")
    return str(etag).strip('"')


class MediaCache:
    """qqbot-media 引用的本地缓存，键是图片内容的 MD5。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._entries: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            self._entries = {k: v for k, v in raw.items() if isinstance(v, dict)}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._entries, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def get(self, key: str) -> str | None:
        entry = self._entries.get(key)
        if not entry:
            return None
        if time.time() - float(entry.get("ts") or 0) > CACHE_TTL_SECONDS:
            self._entries.pop(key, None)
            return None
        url = entry.get("url")
        return url if isinstance(url, str) and url else None

    def put(self, key: str, url: str, image_id: str = "") -> None:
        self._entries[key] = {"url": url, "image_id": image_id, "ts": time.time()}
        # 定期清掉过期项，别让文件无限增长。
        now = time.time()
        self._entries = {
            k: v
            for k, v in self._entries.items()
            if now - float(v.get("ts") or 0) <= CACHE_TTL_SECONDS
        }
        self._save()


    def drop_by_image_ids(self, image_ids: set[str]) -> int:
        """删掉引用了已删除图片的缓存项。

        留在缓存里的死链接会被下次请求直接拿去用，客户端报 40035009，
        所以删除素材必须同步清缓存。
        """

        if not image_ids:
            return 0
        before = len(self._entries)
        self._entries = {
            k: v
            for k, v in self._entries.items()
            if str(v.get("image_id") or "") not in image_ids
        }
        removed = before - len(self._entries)
        if removed:
            self._save()
        return removed


async def _api(event: Any, method: str, path: str, **kwargs: Any) -> Any:
    """调 QQ 开放接口。

    走 botpy 的 Route + 适配器持有的 HTTP 客户端，和 AstrBot 自身发消息用的是
    同一套鉴权，插件不需要再管 access token。
    """

    from botpy.http import Route

    return await event.bot.api._http.request(Route(method, path), **kwargs)


async def _list_images(event: Any) -> list[dict[str, Any]]:
    """翻页拉取当前机器人的有效素材列表。失败时返回已拿到的部分。"""

    images: list[dict[str, Any]] = []
    cursor = ""
    for _ in range(MAX_LIST_PAGES):
        path = "/v2/media-images"
        if cursor:
            path += f"?cursor={cursor}"
        try:
            result = await _api(event, "GET", path)
        except Exception:  # noqa: BLE001 - 查询失败不影响发消息
            break
        if not isinstance(result, dict):
            break
        batch = result.get("images")
        if isinstance(batch, list):
            images.extend(i for i in batch if isinstance(i, dict))
        cursor = str(result.get("next_cursor") or "")
        if not cursor:
            break
    return images


async def _delete_image(event: Any, image_id: str) -> bool:
    """删除一张素材，释放配额。失败返回 False，不抛异常。"""

    if not image_id:
        return False
    try:
        await _api(event, "DELETE", f"/v2/media-images/{image_id}/delete")
        return True
    except Exception:  # noqa: BLE001 - 单张删不掉就留着，别影响发消息
        return False


async def cleanup_images(
    event: Any, cache: MediaCache | None = None, keep: int = KEEP_IMAGES
) -> int:
    """只保留最近 keep 张本插件素材，其余删掉并同步清缓存。

    只在「本插件上传的文件名前缀」范围内动手，别的插件的素材一律不碰。
    返回实际删掉的张数。
    """

    images = await _list_images(event)
    ours = [
        i
        for i in images
        if str(i.get("file_name") or "").startswith(PLUGIN_FILE_PREFIX)
    ]
    if len(ours) <= keep:
        return 0

    # 按上传时间倒序，最近 keep 张留着。
    ours.sort(key=lambda i: int(i.get("created_at") or 0), reverse=True)
    doomed = ours[keep:]

    deleted: set[str] = set()
    for item in doomed:
        image_id = str(item.get("image_id") or "")
        if await _delete_image(event, image_id):
            deleted.add(image_id)

    if cache is not None and deleted:
        cache.drop_by_image_ids(deleted)
    return len(deleted)


async def upload_image(
    event: Any,
    png: bytes,
    cache: MediaCache | None = None,
    *,
    cleanup: bool = True,
) -> str | None:
    """上传图片并返回 qqbot-media:// 引用。

    Args:
        event: QQ 官方机器人的消息事件（要能拿到 event.bot.api）。
        png: 图片二进制。
        cache: 可选缓存；命中就不再重复上传。
        cleanup: 上传成功后是否顺手清理旧素材（避免撞 100 张上限）。

    Returns:
        qqbot-media:// 引用；任何一步失败都返回 None，由调用方回退。
    """

    if not png or len(png) > MAX_IMAGE_BYTES:
        return None

    digest = hashlib.md5(png).hexdigest()
    if cache is not None:
        cached = cache.get(digest)
        if cached:
            return cached

    try:
        payload = {
            "file_name": f"{PLUGIN_FILE_PREFIX}{digest[:12]}.png",
            "file_size": len(png),
            "content_type": "image/png",
            "md5": digest,
            "sha1": hashlib.sha1(png).hexdigest(),
        }
        try:
            prepared = await _api(
                event,
                "POST",
                "/v2/media-images/prepare",
                json=payload,
            )
        except Exception as exc:  # noqa: BLE001
            # 40035007 = 素材数量超上限。先把旧素材压到只剩最新 1 张，再重试一次。
            if "40035007" not in str(exc):
                raise
            _logger.warning(f"{_LOG} 素材数量已达上限，清理旧素材后重试")
            await cleanup_images(event, cache, keep=1)
            prepared = await _api(
                event,
                "POST",
                "/v2/media-images/prepare",
                json=payload,
            )
        if not isinstance(prepared, dict):
            return None
        presigned_url = prepared.get("presigned_url")
        upload_id = prepared.get("upload_id")
        if not presigned_url or not upload_id:
            return None

        # PUT 是同步阻塞调用，丢线程池里跑。
        etag_md5 = await asyncio.to_thread(_put_presigned, str(presigned_url), png)

        completed = await _api(
            event,
            "POST",
            "/v2/media-images/complete",
            json={"upload_id": upload_id, "md5": etag_md5},
        )
        if not isinstance(completed, dict):
            return None
        url = completed.get("url")
        if not isinstance(url, str) or not url:
            return None

        if cache is not None:
            cache.put(digest, url, str(completed.get("image_id") or ""))

        if cleanup:
            # 新的传上去了，把更早的删掉，素材库稳定占用 KEEP_IMAGES 张。
            try:
                removed = await cleanup_images(event, cache)
                if removed:
                    _logger.debug(f"{_LOG} 清理了 {removed} 张旧素材")
            except Exception:  # noqa: BLE001 - 清理失败不影响本次发送
                pass

        return url
    except Exception:  # noqa: BLE001 - 上传失败只影响"图更大"，不该让命令失败
        return None


def image_markdown(url: str, width: int, height: int, alt: str = "未来任务列表") -> str:
    """拼 QQ markdown 的内联图片。

    尺寸写死成实际像素，客户端按这个比例排版，不会被压成缩略图。
    """

    return f"![{alt} #{int(width)}px #{int(height)}px]({url})"
