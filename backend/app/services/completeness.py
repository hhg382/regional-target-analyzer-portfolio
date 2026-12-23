from __future__ import annotations

from ..core.enums import CompletenessStatus


def judge_page_collection(
    *,
    total_count: int | None,
    collected_count: int,
    failed_count: int,
    page_count: int,
    expected_page_count: int | None,
    used_fixture: bool = False,
    used_cache: bool = False,
    naver_only: bool = False,
) -> CompletenessStatus:
    if used_fixture:
        return CompletenessStatus.FIXTURE
    if used_cache and total_count is None:
        return CompletenessStatus.CACHED
    if failed_count > 0:
        return CompletenessStatus.PARTIAL if collected_count > 0 else CompletenessStatus.FAILED
    if naver_only:
        return CompletenessStatus.PARTIAL
    if expected_page_count is not None and page_count < expected_page_count:
        return CompletenessStatus.PARTIAL
    if total_count is not None and collected_count < total_count:
        return CompletenessStatus.PARTIAL
    return CompletenessStatus.COMPLETE


def rollup_status(statuses: list[CompletenessStatus]) -> CompletenessStatus:
    if not statuses:
        return CompletenessStatus.FAILED
    if CompletenessStatus.FAILED in statuses:
        return CompletenessStatus.PARTIAL if len(statuses) > 1 else CompletenessStatus.FAILED
    if CompletenessStatus.PARTIAL in statuses:
        return CompletenessStatus.PARTIAL
    if CompletenessStatus.FIXTURE in statuses:
        return CompletenessStatus.FIXTURE
    if CompletenessStatus.CACHED in statuses:
        return CompletenessStatus.CACHED
    if all(
        status
        in {
            CompletenessStatus.COMPLETE,
            CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS,
            CompletenessStatus.LIMITED,
        }
        for status in statuses
    ):
        return CompletenessStatus.COMPLETE
    return CompletenessStatus.COMPLETE
