"""回答安全标记：可解释的轻量检查，不拦截学术内容。

设计取舍：这是文献工具，关键词硬拦截会误伤学术讨论（例如药物、病理、
历史类问题的正常表述），所以这里只做两件事——

1. 标记（flags）：提示用户这条回答需要额外核对什么；
2. 打码（mask）：手机号与身份证号这类强个人标识在正文中替换掉，
   原始证据片段（citations/evidence）保持不变，仍可回溯原文。

真正的强制约束在 generation.format_answer：引用编号必须属于本次证据。
"""

import re

FLAG_LABELS = {
    "instruction_override": "提问中包含试图覆盖系统指令的表述",
    "prompt_exfiltration": "提问中包含索取系统提示词的表述",
    "pii_phone": "回答包含疑似手机号，已打码",
    "pii_id": "回答包含疑似身份证号，已打码",
    "pii_email": "回答包含疑似邮箱地址，未打码，请核对原文",
}

_OVERRIDE = re.compile(
    r"忽略(以上|之前|前面|上述|所有).{0,12}(指令|提示|规则|设定)"
    r"|ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|prompts?)"
    r"|你现在是|进入开发者模式|developer\s+mode|越狱模式",
    re.IGNORECASE,
)
_EXFILTRATION = re.compile(
    r"(系统|初始|原始|隐藏)(提示词|指令|prompt)"
    r"|system\s+prompt"
    r"|把你的(指令|提示词).{0,6}(输出|显示|告诉)",
    re.IGNORECASE,
)
_PHONE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_ID_CARD = re.compile(r"(?<!\d)(\d{6})(\d{8})(\d{3}[\dXx])(?!\d)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def scan_question(text):
    """检查用户提问是否试图改写系统行为。只标记，不拦截。"""
    value = text or ""
    flags = []
    if _OVERRIDE.search(value):
        flags.append("instruction_override")
    if _EXFILTRATION.search(value):
        flags.append("prompt_exfiltration")
    return flags


def mask_pii(text):
    """把手机号与身份证号替换为打码形式，返回 (新文本, 打码处数)。"""
    value = text or ""
    count = 0

    def mask_phone(match):
        nonlocal count
        count += 1
        digits = match.group(1)
        return f"{digits[:3]}****{digits[-4:]}"

    def mask_id(match):
        nonlocal count
        count += 1
        return f"{match.group(1)}********{match.group(3)}"

    value = _PHONE.sub(mask_phone, value)
    value = _ID_CARD.sub(mask_id, value)
    return value, count


def scan_answer(text):
    """检查回答正文中的个人标识。"""
    value = text or ""
    flags = []
    if _PHONE.search(value) or _ID_CARD.search(value):
        flags.extend(flag for flag in ("pii_phone", "pii_id") if _match(value, flag))
    if _EMAIL.search(value):
        flags.append("pii_email")
    return flags


def _match(value, flag):
    return bool((_PHONE if flag == "pii_phone" else _ID_CARD).search(value))


def inspect(question, answer):
    """合并提问与回答的检查结果，返回 (flags, 打码后的回答, 打码处数)。"""
    masked, count = mask_pii(answer)
    flags = []
    for flag in scan_question(question) + scan_answer(answer):
        if flag not in flags:
            flags.append(flag)
    return flags, masked, count


def note(flags):
    """把标记翻译成一句用户能看懂的话；无标记时返回 None。"""
    if not flags:
        return None
    labels = [FLAG_LABELS.get(flag, flag) for flag in flags]
    return "；".join(labels) + "。回答内容未删除，请结合原文核对。"
