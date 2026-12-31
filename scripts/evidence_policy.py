"""自动清单与外部证据的独立性检查，不操作任务状态。"""
from hashlib import sha256
import json
from pathlib import Path
import re


def fingerprint(data):
    return sha256(data).hexdigest()


def store_receipt(raw, kind, entry):
    # 只写一次。原始收据和工作树同时被同权限操作者改写不在此信任边界内。
    with (raw / (kind + ".receipt")).open("x", encoding="utf8", newline="\n") as f:
        json.dump(entry, f, ensure_ascii=False, sort_keys=True)


def check_receipts(raw, entries):
    originals = {p.stem: json.loads(p.read_text("utf8")) for p in raw.glob("*.receipt")}
    if not isinstance(entries, dict) or entries != originals:
        raise ValueError("自动采集清单与原始收据不一致，保留失败轮次并重测")


def manual_entry(name, raw, output):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*\.(txt|png|jpg|jpeg)", name):
        raise ValueError("请使用独立的外部证据文件名")
    if not output.strip():
        raise ValueError("外部证据为空")
    entry = dict(raw=fingerprint(raw), delivery=fingerprint(output))
    if name.endswith(".png"):
        if (not raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                or not raw.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
            raise ValueError("PNG 结构异常")
        entry.update(width=int.from_bytes(raw[16:20], "big"), height=int.from_bytes(raw[20:24], "big"))
        if min(entry["width"], entry["height"]) < 1:
            raise ValueError("PNG 尺寸异常")
    elif name.endswith((".jpg", ".jpeg")) and not (raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9")):
        raise ValueError("JPEG 结构异常")
    return entry


def check_images(folder, entries):
    files = {p.relative_to(folder) for p in folder.rglob("*")
             if p.suffix.lower() in {".png", ".jpg", ".jpeg"}}
    expected = {Path("manual") / name for name in entries if not name.endswith(".txt")}
    if files != expected:
        raise ValueError("截图必须经 collect 导入并与独立清单一致")
