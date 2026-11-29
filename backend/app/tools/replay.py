from typing import Any

from pydantic import BaseModel, Field

from backend.app.core.models import Franchise, Player


class Sale(BaseModel):
    player_id: str
    team: str
    price_cr: float = Field(gt=0, le=1000)


def apply_sale(team: Franchise, player: Player, sale: Sale,
               max_squad: int, max_overseas: int) -> Franchise:
    if sale.price_cr < player.base_price_cr or sale.price_cr > team.purse_cr:
        raise ValueError("Sale price must fit the buyer's purse and meet the base price")
    if len(team.squad) >= max_squad:
        raise ValueError("Buyer squad is full")
    if player.is_overseas and team.overseas_count >= max_overseas:
        raise ValueError("Buyer has no overseas slot")
    return Franchise.model_validate({
        **team.model_dump(), "purse_cr": round(team.purse_cr - sale.price_cr, 2),
        "overseas_count": team.overseas_count + int(player.is_overseas),
        "squad": [*team.squad, player.model_dump()],
    })


def diff(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prior = {row["player_id"]: row for row in before}
    current = {row["player_id"]: row for row in after}
    return [{"name": (current.get(pid) or prior[pid])["name"],
             "old_rank": prior.get(pid, {}).get("rank"),
             "new_rank": current.get(pid, {}).get("rank"),
             "old_ceiling": prior.get(pid, {}).get("ceiling_cr"),
             "new_ceiling": current.get(pid, {}).get("ceiling_cr")}
            for pid in dict.fromkeys([*prior, *current])
            if prior.get(pid) != current.get(pid)]
