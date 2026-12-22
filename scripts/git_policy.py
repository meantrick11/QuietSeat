"""纯规则层。只接收值与字节，不访问文件、Git、进程、时钟或工作流。"""
import json
import re


def require(ok, code, advice):
    if not ok:
        raise ValueError(f"{code} · {advice}")


def parse(raw):
    try:
        p = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("CONFIG-01 · 检查策略 JSON") from exc
    groups = {"types", "scopes", "blocked", "suffixes", "binary"}
    fields = groups | {"version", "header", "chinese", "trailer", "max_bytes"}
    require(isinstance(p, dict) and set(p) == fields and type(p["version"]) is int and p["version"] == 1
            and all(type(p[k]) is bool for k in ("chinese", "trailer"))
            and all(type(p[k]) is int and p[k] > 0 for k in ("header", "max_bytes"))
            and all(isinstance(p[k], list) and p[k] and all(isinstance(x, str) and x for x in p[k])
                    for k in groups), "CONFIG-02", "策略字段缺失或类型错误")
    return p


def branch(p, value, task):
    kind, _, rest = value.partition("/")
    require(kind in p["types"] and re.fullmatch(re.escape(task.lower()) + r"-[a-z0-9][a-z0-9-]*", rest),
            "BRANCH-01", "核对任务编号与分支")


def message(p, text, task):
    lines = text.splitlines()
    title = lines[0] if lines else ""
    m = re.fullmatch(r"([a-z]+)\(([a-z0-9_-]+)\)(!)?: (\S.*)", title)
    require(m and m[1] in p["types"] and m[2] in p["scopes"] and len(title) <= p["header"]
            and (not p["chinese"] or re.search("[一-鿿]", m[4]))
            and not title.endswith(("。", ".", " ")) and (len(lines) == 1 or not lines[1]),
            "MSG-01", "检查类型、范围、标题长度、语言与正文空行")
    if p["trailer"]:
        require(task and [s for s in lines if s.startswith("Task:")] == ["Task: " + task]
                and lines[-1] == "Task: " + task, "MSG-02", "核对唯一任务尾注")
    if m[3]:
        require(re.search(r"(?m)^BREAKING CHANGE: " + (".*[一-鿿]" if p["chinese"] else r"\S"), text),
                "MSG-03", "补充破坏性变更说明")


def path(p, name):
    for part in name.lower().replace("\\", "/").split("/"):
        require(part not in (*p["blocked"], "", ".", "..", ".env")
                and not (part.startswith(".env.") and part != ".env.example")
                and not part.endswith(tuple(p["suffixes"])), "FILE-01", "移除敏感或生成文件 " + name)


def blob(p, name, mode, raw):
    path(p, name)
    require(mode in ("100644", "100755") and len(raw) <= p["max_bytes"],
            "FILE-02", "核对文件类型和大小 " + name)
    if name.lower().endswith(tuple(p["binary"])):
        return
    try:
        text = raw.decode("utf8")
    except UnicodeError as exc:
        raise ValueError("FILE-03 · 要求 UTF-8 " + name) from exc
    require(not text.startswith("\ufeff") and "\x00" not in text and "\r" not in text
            and not re.search(r"(?m)^(?:<{7}|={7}|>{7})(?: |$)|[ \t]+$", text)
            and not text.endswith("\n\n"), "FILE-04", "检查换行、空白和冲突标记 " + name)


def updates(rows, target, head, old):
    require(len(rows) == 1, "PUSH-01", "每次只允许一个已检查的引用")
    parts = rows[0].split()
    require(len(parts) == 4 and parts[1:] == [head, "refs/heads/" + target, old]
            and head != "0" * len(head), "PUSH-02", "核对提交、目标引用和远端起点")
