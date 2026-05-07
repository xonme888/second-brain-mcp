"""InMemoryCardRepository — CardRepositoryPort 의 인메모리 구현."""

from __future__ import annotations

from second_brain.domain.entities import Card
from shared.domain.values import CardId


class InMemoryCardRepository:
    """카드를 인메모리 dict 에 보관하는 저장소."""

    def __init__(self) -> None:
        self._cards: dict[CardId, Card] = {}

    async def save(self, *, card: Card) -> None:
        self._cards[card.id] = card

    async def get(self, *, card_id: CardId) -> Card | None:
        return self._cards.get(card_id)

    def count(self) -> int:
        """저장된 카드 수 (관찰용)."""
        return len(self._cards)
