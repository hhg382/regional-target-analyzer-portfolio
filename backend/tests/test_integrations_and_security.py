import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.core.enums import CompletenessStatus, DuplicateDecision, MappingStatus
from app.integrations.kakao.client import select_admin_region
from app.integrations.kakao_places import KakaoPlaceClient, kakao_document_to_business
from app.integrations.kakao_places.models import KAKAO_PLACE_EXPOSED_LIMIT, KakaoPlacePage
from app.integrations.naver import client as naver_client_module
from app.integrations.naver.client import naver_coord_to_float, parse_naver_item
from app.integrations.semas.client import PageResult, SemasClient, _normalize_semas_items
from app.schemas import BusinessRecord
from app.services import regions as regions_module
from app.services.api_connection import (
    PublicDataApiConnectionTester,
    _extract_public_data_error,
    classify_public_data_failure,
)
from app.services.cache import cache_is_valid
from app.services.completeness import judge_page_collection
from app.services.dedupe import classify_duplicate, merge_high_confidence
from app.services.keywords import match_keywords
from app.services.place_search import filter_requested_region
from app.utils.security import (
    mask_secret,
    normalize_data_go_service_key_for_url,
    redact_secret_text,
    sanitize_for_excel,
)
from app.utils.text import normalize_text


class FakeSemasClient(SemasClient):
    def __init__(self):
        super().__init__(service_key="decoded/key+value")
        self.page_size = 2
        self.calls = 0
        self.fail_once = True

    async def fetch_page(self, div_id: str, key: str, page_no: int, *, cancellation=None) -> PageResult:
        self.calls += 1
        if page_no == 2 and self.fail_once:
            self.fail_once = False
            return PageResult([{"bizesId": "3", "bizesNm": "전기스쿠터", "indsSclsNm": "전기스쿠터"}], 3, 2, 2)
        return PageResult(
            [
                {"bizesId": "1", "bizesNm": "예시A모터스", "indsSclsNm": "오토바이판매"},
                {"bizesId": "2", "bizesNm": "무관한가게", "indsSclsNm": "카페"},
            ],
            3,
            1,
            2,
        )


def _client_factory(status_code: int, payload: dict | str, content_type: str = "application/json"):
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(payload, dict):
            return httpx.Response(
                status_code,
                json=payload,
                headers={"content-type": content_type},
                request=request,
            )
        return httpx.Response(
            status_code,
            text=payload,
            headers={"content-type": content_type},
            request=request,
        )

    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def test_semas_fetch_all_pages_and_filters_keywords():
    client = FakeSemasClient()
    businesses, step = asyncio.run(client.fetch_all("signguCd", "47290", ["오토바이", "전기스쿠터"]))
    assert client.calls == 2
    assert step.status == CompletenessStatus.COMPLETE
    assert {business.name for business in businesses} == {"예시A모터스", "전기스쿠터"}


def test_semas_fetch_all_without_key_is_failed_not_fixture():
    client = SemasClient(service_key="placeholder")
    client.service_key = ""

    businesses, step = asyncio.run(client.fetch_all("signguCd", "47290", ["오토바이"]))

    assert businesses == []
    assert step.status == CompletenessStatus.FAILED
    assert step.error_code == "MISSING_KEY"


def test_semas_single_item_response_is_normalized_as_one_record():
    single = {"bizesId": "1", "bizesNm": "예시A모터스"}
    assert _normalize_semas_items({"item": single}) == [single]
    assert _normalize_semas_items({"item": [single]}) == [single]


def test_naver_html_and_coordinates_and_empty_telephone():
    business = parse_naver_item(
        {
            "title": "<b>예시A모터스</b>",
            "address": "지번",
            "roadAddress": "도로명",
            "category": "교통&gt;오토바이",
            "telephone": "",
            "mapx": 1269873882,
            "mapy": 375666103,
            "link": "",
        },
        "경산시 오토바이",
    )
    assert business.name == "예시A모터스"
    assert business.phone is None
    assert business.link_type == "네이버 검색 링크"
    assert business.longitude == pytest.approx(126.9873882)
    assert business.latitude == pytest.approx(37.5666103)
    assert naver_coord_to_float("1288209000") == pytest.approx(128.8209)


def test_naver_local_search_uses_official_limited_parameters(monkeypatch):
    captured: dict[str, object] = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"items": [{"title": "상점", "address": "경산시", "roadAddress": "경산시", "mapx": 1288209000, "mapy": 358733000}]}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, *, headers, params):
            captured["url"] = url
            captured["headers"] = headers
            captured["params"] = params
            return FakeResponse()

    monkeypatch.setattr(naver_client_module.httpx, "AsyncClient", FakeAsyncClient)

    client = naver_client_module.NaverLocalClient(client_id="id", client_secret="secret")
    records = asyncio.run(client.search("경상북도 경산시 서부2동 오토바이", "서부2동"))

    assert captured["params"] == {"query": "경상북도 경산시 서부2동 오토바이", "display": 5, "start": 1, "sort": "random"}
    assert "X-Naver-Client-Id" in captured["headers"]
    assert records[0].raw["limit_reason"] == "Naver Local Search display<=5, start=1; no official pagination"


def test_kakao_selects_admin_region_h():
    region = select_admin_region(
        [
            {"region_type": "B", "code": "1", "region_1depth_name": "A"},
            {
                "region_type": "H",
                "code": "2",
                "region_1depth_name": "경상북도",
                "region_2depth_name": "경산시",
                "region_3depth_name": "하양읍",
                "address_name": "경상북도 경산시 하양읍",
            },
        ]
    )
    assert region is not None
    assert region.code == "2"
    assert region.dong == "하양읍"


def test_kakao_place_search_pages_until_exposed_limit_and_caches():
    calls: list[tuple[str, int, str | None]] = []

    class FakeKakaoPlaceClient(KakaoPlaceClient):
        def __init__(self):
            self.rest_api_key = "secret"
            self.timeout = 1
            self.max_retries = 1
            self._cache = {}

        async def _fetch_page(self, query: str, *, page: int, rect: str | None = None, cancellation=None):
            calls.append((query, page, rect))
            documents = [{"id": f"{page}-{index}", "place_name": "상점"} for index in range(15)]
            return KakaoPlacePage(query=query, page=page, documents=documents, total_count=100, pageable_count=60, is_end=False), 0

    client = FakeKakaoPlaceClient()
    first = asyncio.run(client.search_keyword("경상북도 경산시 서부2동 오토바이", rect="128,35,129,36"))
    second = asyncio.run(client.search_keyword("경상북도 경산시 서부2동 오토바이", rect="128,35,129,36"))

    assert len(first.documents) == KAKAO_PLACE_EXPOSED_LIMIT
    assert first.page_count == 3
    assert second is first
    assert calls == [
        ("경상북도 경산시 서부2동 오토바이", 1, "128,35,129,36"),
        ("경상북도 경산시 서부2동 오토바이", 2, "128,35,129,36"),
        ("경상북도 경산시 서부2동 오토바이", 3, "128,35,129,36"),
    ]


def test_kakao_place_parser_and_requested_region_filter():
    inside = kakao_document_to_business(
        {
            "id": "1",
            "place_name": "서부 모터스",
            "address_name": "경북 경산시 서부2동 1",
            "road_address_name": "경북 경산시 서부2동 도로 1",
            "category_name": "교통 > 오토바이",
            "x": "128.741",
            "y": "35.825",
            "phone": "000-000-0000",
            "place_url": "https://place.map.kakao.com/1",
        },
        query="경상북도 경산시 서부2동 오토바이",
        sido="경상북도",
        sigungu="경산시",
        dong="서부2동",
        keyword="오토바이",
    )
    outside = inside.model_copy(
        deep=True,
        update={"id": "2", "lot_address": "경북 영천시 중앙동 1", "road_address": "경북 영천시 중앙동 도로 1"},
    )

    kept, rejected = filter_requested_region([inside, outside], sido="경상북도", sigungu="경산시", dong="서부2동")

    assert kept == [inside]
    assert rejected[0].mapping_status.value == "outside_requested_region"
    assert inside.source_record_ids == ["1"]
    assert inside.link_type == "kakao"


def test_place_region_filter_rejects_same_sigungu_wrong_dong_from_external_search():
    kakao_wrong_dong = kakao_document_to_business(
        {
            "id": "wrong-dong",
            "place_name": "중앙동 모터스",
            "address_name": "경북 경산시 중앙동 1",
            "road_address_name": "경북 경산시 중앙동 도로 1",
            "category_name": "교통 > 오토바이",
            "x": "128.741",
            "y": "35.825",
            "phone": "000-000-0000",
            "place_url": "https://place.map.kakao.com/wrong-dong",
        },
        query="경상북도 경산시 서부2동 오토바이",
        sido="경상북도",
        sigungu="경산시",
        dong="서부2동",
        keyword="오토바이",
    )
    naver_wrong_dong = parse_naver_item(
        {
            "title": "중앙동 모터스",
            "address": "경북 경산시 중앙동 1",
            "roadAddress": "경북 경산시 중앙동 도로 1",
            "category": "교통>오토바이",
            "telephone": "",
            "mapx": 1288209000,
            "mapy": 358733000,
            "link": "",
        },
        "경상북도 경산시 서부2동 오토바이",
        "서부2동",
    )

    kept, rejected = filter_requested_region(
        [kakao_wrong_dong, naver_wrong_dong],
        sido="경상북도",
        sigungu="경산시",
        dong="서부2동",
    )

    assert kept == []
    assert len(rejected) == 2
    assert all(record.admin_dong_name is None for record in rejected)
    assert all(record.mapping_status == MappingStatus.OUTSIDE_REQUESTED_REGION for record in rejected)


def test_region_fallback_contains_representative_exceptions(monkeypatch):
    monkeypatch.setattr(regions_module, "_catalog_rows", lambda: [])

    assert "수원시 영통구" in {item.sigungu for item in regions_module.list_sigungu("경기도")}
    assert "정관읍" in {item.dong for item in regions_module.list_dongs("부산광역시", "기장군")}
    assert "광교1동" in {item.dong for item in regions_module.list_dongs("경기도", "수원시 영통구")}


def test_duplicate_classification_requires_more_than_name():
    left = BusinessRecord(id="1", name="예시A모터스", road_address="경산시 가상도로 A", latitude=35.0, longitude=128.0, sources=["SEMAS"])
    same = BusinessRecord(id="2", name="(주)예시A모터스", road_address="경산시 가상도로 A", latitude=35.0001, longitude=128.0001, sources=["NAVER"])
    name_only = BusinessRecord(id="3", name="예시A모터스", road_address="다른 주소", sources=["NAVER"])
    assert classify_duplicate(left, same) in {DuplicateDecision.EXACT, DuplicateDecision.HIGH_CONFIDENCE}
    assert classify_duplicate(left, name_only) == DuplicateDecision.POSSIBLE_DUPLICATE


def test_merge_keeps_source_priority_and_record_ids():
    semas = BusinessRecord(
        id="SEMAS:1",
        name="예시A모터스",
        road_address="경산시 가상도로 A",
        lot_address="경산시 하양읍 10",
        admin_dong_code="4729025000",
        admin_dong_name="하양읍",
        category_small="오토바이판매",
        industry_code="S001",
        phone="000-111-1111",
        latitude=35.0,
        longitude=128.0,
        sources=["SEMAS"],
        source_record_ids=["semas-1"],
    )
    kakao = BusinessRecord(
        id="KAKAO:1",
        name="예시A모터스",
        road_address="경산시 가상도로 A",
        lot_address="경산시 하양읍 10",
        phone="000-222-2222",
        latitude=35.0001,
        longitude=128.0001,
        link_url="https://place.map.kakao.com/1",
        kakao_place_url="https://place.map.kakao.com/1",
        category_small="카카오 오토바이",
        kakao_category="교통 > 오토바이",
        sources=["KAKAO"],
        source_record_ids=["kakao-1"],
    )
    naver = BusinessRecord(
        id="NAVER:1",
        name="예시A모터스",
        road_address="경산시 가상도로 A",
        lot_address="경산시 하양읍 10",
        link_url="https://search.naver.com/search.naver?query=예시A모터스",
        naver_link_url="https://search.naver.com/search.naver?query=예시A모터스",
        category_small="네이버 오토바이",
        naver_category="교통>오토바이",
        sources=["NAVER"],
        source_record_ids=["naver-1"],
    )

    merged = merge_high_confidence([naver, kakao, semas])

    assert len(merged) == 1
    assert merged[0].sources == ["SEMAS", "KAKAO", "NAVER"]
    assert merged[0].source_record_ids == ["semas-1", "kakao-1", "naver-1"]
    assert merged[0].primary_source == "SEMAS"
    assert merged[0].phone == "000-222-2222"
    assert merged[0].latitude == pytest.approx(35.0001)
    assert merged[0].longitude == pytest.approx(128.0001)
    assert merged[0].kakao_place_url == "https://place.map.kakao.com/1"
    assert merged[0].naver_link_url == "https://search.naver.com/search.naver?query=예시A모터스"
    assert merged[0].category_small == "오토바이판매"
    assert merged[0].industry_code == "S001"
    assert merged[0].admin_dong_code == "4729025000"
    assert set(merged[0].overwritten_fields) >= {"phone", "latitude", "longitude"}
    assert merged[0].field_sources["phone"] == "KAKAO"
    assert merged[0].field_sources["category_small"] == "SEMAS"


def test_keyword_normalization_and_match_basis():
    assert normalize_text("㈜ 경산-모터스") == "경산 모터스"
    matches = match_keywords({"상호명": "<b>예시A모터스</b>"}, ["모터스"])
    assert matches[0].matched_field == "상호명"
    assert matches[0].matched_keyword == "모터스"


def test_excel_formula_injection_masking_and_service_key_encoding():
    assert sanitize_for_excel("=cmd") == "'=cmd"
    assert mask_secret("abcd1234wxyz") == "abcd********wxyz"
    encoded = normalize_data_go_service_key_for_url("abc/+=")
    assert encoded == "abc%2F%2B%3D"
    assert normalize_data_go_service_key_for_url(encoded) == encoded


def test_redact_secret_text_removes_query_service_key_from_httpx_error():
    request = httpx.Request("GET", "https://example.invalid/api?serviceKey=DUMMY_SECRET_VALUE&x=1")
    response = httpx.Response(500, request=request, text="failed")
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        response.raise_for_status()

    redacted = redact_secret_text(str(exc_info.value), ["DUMMY_SECRET_VALUE"])

    assert "DUMMY_SECRET_VALUE" not in redacted
    assert "serviceKey=[REDACTED]" in redacted


def test_public_data_connection_success_uses_schema_without_exposing_key():
    tester = PublicDataApiConnectionTester(
        client_factory=_client_factory(200, {"response": {"body": {"items": []}}})
    )
    status = tester.test_semas("secret/key+value", datetime.now(UTC))
    assert status.connection_status == "ok"
    assert status.credential_valid is True
    assert "secret/key+value" not in str(status.model_dump())


def test_public_data_connection_failure_is_isolated_and_redacted():
    tester = PublicDataApiConnectionTester(
        client_factory=_client_factory(401, "Unauthorized secret/key+value", "text/plain")
    )
    status = tester.test_population("secret/key+value", datetime.now(UTC))
    assert status.connection_status == "failed"
    assert status.credential_valid is False
    assert status.error_code == "UNAUTHORIZED"
    assert "secret/key+value" not in str(status.model_dump())


def test_mois_response_head_11_is_missing_required_parameters():
    payload = {
        "Response": {
            "head": {
                "resultCode": "11",
                "resultMsg": "NO_MANDATORY_REQUEST_PARAMETERS_ERROR",
            }
        }
    }
    code, message = _extract_public_data_error(payload, "")
    assert code == "11"
    assert message == "NO_MANDATORY_REQUEST_PARAMETERS_ERROR"
    assert (
        classify_public_data_failure(status_code=200, error_code=code, error_message=message)
        == "missing_required_parameters"
    )

    tester = PublicDataApiConnectionTester(client_factory=_client_factory(200, payload))
    status = tester.test_population("secret/key+value", datetime.now(UTC))
    assert status.connection_status == "failed"
    assert status.error_code == "11"
    assert status.diagnosis == "missing_required_parameters"
    assert "secret/key+value" not in str(status.model_dump())


def test_cache_and_completeness_judgement():
    now = datetime.now(UTC)
    assert cache_is_valid(now + timedelta(days=1), now)
    assert not cache_is_valid(now - timedelta(seconds=1), now)
    assert judge_page_collection(
        total_count=10,
        collected_count=10,
        failed_count=0,
        page_count=2,
        expected_page_count=2,
    ) == CompletenessStatus.COMPLETE
    assert judge_page_collection(
        total_count=10,
        collected_count=5,
        failed_count=0,
        page_count=1,
        expected_page_count=2,
    ) == CompletenessStatus.PARTIAL
    assert judge_page_collection(
        total_count=5,
        collected_count=5,
        failed_count=0,
        page_count=1,
        expected_page_count=1,
        naver_only=True,
    ) == CompletenessStatus.PARTIAL
