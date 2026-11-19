"""Connect managed round knowledge to the approved read-only CANNBot worker."""

import math
import re

from ...harness.records.evidence import relative_location
from ...knowledge.channels import ChannelRegistry, search_channels
from . import SCORE_SCALE, CannbotChannel, project

SCORE_SCALES = (SCORE_SCALE, "knowledge-search.v5")


class CannbotRoundKnowledge:
    def search(self, query, *, settings, limit, timeout):
        channel = CannbotChannel()
        results = search_channels(
            ChannelRegistry([channel]), query, backend=settings["backend"],
            platform=settings["platform"], limit=limit, timeout=min(8.0, timeout),
        )
        result, = results
        revision = result.status.revision
        if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
            revision = None
        # Select metadata explicitly. The channel view also contains prose, open
        # commands and worker diagnostics, none of which belongs in a receipt.
        items = [
            {"locator": hit.locator, "card_sha256": hit.card_sha256,
             "score": hit.score if math.isfinite(hit.score) else None}
            for hit in result.items
            if relative_location(hit.locator) == hit.locator
            and re.fullmatch(r"[a-f0-9]{64}", hit.card_sha256)
        ]
        return {
            "state": result.status.state, "revision": revision, "items": items,
            "count": len(result.items), "elapsed_ms": result.elapsed_ms,
            "score_scale": result.score_scale if result.score_scale in SCORE_SCALES else None,
        }

    def read(self, locator, *, revision, card_sha256, page, timeout):
        try:
            result = project.read(
                locator, expected_revision=revision, expected_sha256=card_sha256, page=page,
                timeout=min(15.0, timeout),
            )
        except project.ChannelFailure as exc:
            reason = f"CANNBot read failed ({exc.state}); check the grant or search again"
            raise ValueError(reason) from None
        if (
            result.get("state") != "ok" or result.get("locator") != locator
            or result.get("card_sha256") != card_sha256 or result.get("revision") != revision
            or result.get("page") != page or not isinstance(result.get("pages"), int)
        ):
            raise ValueError("CANNBot read did not match the recorded search")
        if page > result["pages"]:
            raise ValueError("CANNBot page is outside the card")
        if not isinstance(result.get("text"), str) or not result["text"].strip():
            raise ValueError("CANNBot returned an empty card page")
        return {key: result[key] for key in ("text", "page", "pages")}
