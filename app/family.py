"""가족 데이터를 볼 수 있는 사람을 가르는 한 곳.

카드 결제, 기후, 영수증 같은 가족 데이터 도구는 결과를 보게 될 사람이 모두 가족일 때만 돌린다.
"""
from __future__ import annotations

FAMILY_TOOLS: frozenset[str] = frozenset({"card_payments", "climate", "receipt_query"})


def is_family(email: str | None) -> bool:
    # 처제가 오는 날 바꿀 유일한 곳. 지금은 모두 가족이다.
    return True


def may_see_family_data(user_email: str | None, audience: tuple[str, ...]) -> bool:
    # audience가 비면 AI 대화이므로 요청한 본인만 본다.
    people = audience or (user_email,)
    return all(is_family(e) for e in people)
