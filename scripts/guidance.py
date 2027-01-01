"""只读场景匹配。调用方提供文本与按优先级排列的卡片。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    name: str
    groups: tuple[tuple[str, ...], ...]
    probe: str


def match(text: str, cards: tuple[Card, ...]) -> list[Card]:
    """每组至少命中一词，重复提及不提高优先级。"""
    body = text.casefold()
    return [card for card in cards if card.groups and all(
        any(term and term.casefold() in body for term in group) for group in card.groups)]
