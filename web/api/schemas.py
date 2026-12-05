"""Pydantic response and request models. Each mirrors a dataclass in `core/queries.py`, so the
generated TypeScript types (`web/client/src/api/types.gen.ts`) follow the Python core
(web/CLAUDE.md section 4.1)."""

from datetime import datetime

from pydantic import BaseModel

from core.queries import TopBar


class ContrastPair(BaseModel):
    a_listing_id: int
    b_listing_id: int


class TopBarOut(BaseModel):
    """`queries.TopBar`: what every window's top bar shows (section 6.1)."""

    scenario: str | None
    now: datetime  # demo clock, naive Boston local time (root section 8)
    mode_label: str  # "Ranked by: hybrid model" (R-ML-01)
    generation: str | None  # reset_generation: changes on every scenario load
    suggestions: dict[str, str | None]  # role -> "user:<id>", "signup:<persona>" or "new_audience"
    contrast: ContrastPair | None
    audience_user_id: int | None
    contrast_pick: int | None  # newest contrast_pair_picked event id

    @classmethod
    def from_core(cls, top: TopBar) -> "TopBarOut":
        contrast = ContrastPair(a_listing_id=top.contrast[0], b_listing_id=top.contrast[1]) if top.contrast else None
        return cls(scenario=top.scenario, now=top.now, mode_label=top.mode_label, generation=top.generation,
                   suggestions=dict(top.suggestions), contrast=contrast, audience_user_id=top.audience_user_id,
                   contrast_pick=top.contrast_pick)
