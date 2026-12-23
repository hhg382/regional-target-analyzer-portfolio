from __future__ import annotations

from sqlalchemy import select

from ..database import SessionLocal
from ..models.tables import AdministrativeRegion
from ..schemas import RegionItem

SIDOS = [
    "서울특별시",
    "부산광역시",
    "대구광역시",
    "인천광역시",
    "광주광역시",
    "대전광역시",
    "울산광역시",
    "세종특별자치시",
    "경기도",
    "강원특별자치도",
    "충청북도",
    "충청남도",
    "전북특별자치도",
    "전라남도",
    "경상북도",
    "경상남도",
    "제주특별자치도",
]


SIGUNGU_BY_SIDO = {
    "서울특별시": [
        "종로구",
        "중구",
        "용산구",
        "성동구",
        "광진구",
        "동대문구",
        "중랑구",
        "성북구",
        "강북구",
        "도봉구",
        "노원구",
        "은평구",
        "서대문구",
        "마포구",
        "양천구",
        "강서구",
        "구로구",
        "금천구",
        "영등포구",
        "동작구",
        "관악구",
        "서초구",
        "강남구",
        "송파구",
        "강동구",
    ],
    "부산광역시": ["중구", "서구", "동구", "영도구", "부산진구", "동래구", "남구", "북구", "해운대구", "사하구", "금정구", "강서구", "연제구", "수영구", "사상구", "기장군"],
    "대구광역시": ["중구", "동구", "서구", "남구", "북구", "수성구", "달서구", "달성군", "군위군"],
    "인천광역시": ["중구", "동구", "미추홀구", "연수구", "남동구", "부평구", "계양구", "서구", "강화군", "옹진군"],
    "광주광역시": ["동구", "서구", "남구", "북구", "광산구"],
    "대전광역시": ["동구", "중구", "서구", "유성구", "대덕구"],
    "울산광역시": ["중구", "남구", "동구", "북구", "울주군"],
    "세종특별자치시": ["세종특별자치시"],
    "경기도": [
        "수원시",
        "수원시 영통구",
        "성남시",
        "의정부시",
        "안양시",
        "부천시",
        "광명시",
        "평택시",
        "동두천시",
        "안산시",
        "고양시",
        "과천시",
        "구리시",
        "남양주시",
        "오산시",
        "시흥시",
        "군포시",
        "의왕시",
        "하남시",
        "용인시",
        "파주시",
        "이천시",
        "안성시",
        "김포시",
        "화성시",
        "광주시",
        "양주시",
        "포천시",
        "여주시",
        "연천군",
        "가평군",
        "양평군",
    ],
    "강원특별자치도": ["춘천시", "원주시", "강릉시", "동해시", "태백시", "속초시", "삼척시", "홍천군", "횡성군", "영월군", "평창군", "정선군", "철원군", "화천군", "양구군", "인제군", "고성군", "양양군"],
    "충청북도": ["청주시", "충주시", "제천시", "보은군", "옥천군", "영동군", "증평군", "진천군", "괴산군", "음성군", "단양군"],
    "충청남도": ["천안시", "공주시", "보령시", "아산시", "서산시", "논산시", "계룡시", "당진시", "금산군", "부여군", "서천군", "청양군", "홍성군", "예산군", "태안군"],
    "전북특별자치도": ["전주시", "군산시", "익산시", "정읍시", "남원시", "김제시", "완주군", "진안군", "무주군", "장수군", "임실군", "순창군", "고창군", "부안군"],
    "전라남도": ["목포시", "여수시", "순천시", "나주시", "광양시", "담양군", "곡성군", "구례군", "고흥군", "보성군", "화순군", "장흥군", "강진군", "해남군", "영암군", "무안군", "함평군", "영광군", "장성군", "완도군", "진도군", "신안군"],
    "경상북도": ["포항시", "경주시", "김천시", "안동시", "구미시", "영주시", "영천시", "상주시", "문경시", "경산시", "의성군", "청송군", "영양군", "영덕군", "청도군", "고령군", "성주군", "칠곡군", "예천군", "봉화군", "울진군", "울릉군"],
    "경상남도": ["창원시", "진주시", "통영시", "사천시", "김해시", "밀양시", "거제시", "양산시", "의령군", "함안군", "창녕군", "고성군", "남해군", "하동군", "산청군", "함양군", "거창군", "합천군"],
    "제주특별자치도": ["제주시", "서귀포시"],
}


FIXTURE_DONGS = {
    ("경상북도", "경산시"): [
        RegionItem(sido="경상북도", sigungu="경산시", dong="하양읍", admin_code="4729025300", latitude=35.9133, longitude=128.8209),
        RegionItem(sido="경상북도", sigungu="경산시", dong="진량읍", admin_code="4729025600", latitude=35.8730, longitude=128.8150),
        RegionItem(sido="경상북도", sigungu="경산시", dong="중방동", admin_code="4729051000", latitude=35.8252, longitude=128.7416),
        RegionItem(sido="경상북도", sigungu="경산시", dong="서부1동", admin_code="4729055500", latitude=35.8298, longitude=128.7294),
    ],
    ("경상북도", "경주시"): [
        RegionItem(sido="경상북도", sigungu="경주시", dong="황성동", admin_code="4713057000", latitude=35.8641, longitude=129.2178),
        RegionItem(sido="경상북도", sigungu="경주시", dong="외동읍", admin_code="4713025300", latitude=35.7143, longitude=129.3232),
    ],
    ("대구광역시", "달서구"): [
        RegionItem(sido="대구광역시", sigungu="달서구", dong="월성1동", admin_code="2729057600", latitude=35.8245, longitude=128.5285),
        RegionItem(sido="대구광역시", sigungu="달서구", dong="상인1동", admin_code="2729062400", latitude=35.8184, longitude=128.5374),
    ],
    ("부산광역시", "기장군"): [
        RegionItem(sido="부산광역시", sigungu="기장군", dong="기장읍", admin_code="2671025000", latitude=35.2446, longitude=129.2220),
        RegionItem(sido="부산광역시", sigungu="기장군", dong="정관읍", admin_code="2671025600", latitude=35.3216, longitude=129.1787),
    ],
    ("경기도", "수원시 영통구"): [
        RegionItem(sido="경기도", sigungu="수원시 영통구", dong="광교1동", admin_code="4111758000", latitude=37.2913, longitude=127.0466),
        RegionItem(sido="경기도", sigungu="수원시 영통구", dong="영통1동", admin_code="4111757000", latitude=37.2660, longitude=127.0780),
    ],
    ("전라남도", "순천시"): [
        RegionItem(sido="전라남도", sigungu="순천시", dong="해룡면", admin_code="4615025300", latitude=34.9130, longitude=127.5376),
        RegionItem(sido="전라남도", sigungu="순천시", dong="조례동", admin_code="4615069000", latitude=34.9546, longitude=127.5239),
    ],
    ("강원특별자치도", "홍천군"): [
        RegionItem(sido="강원특별자치도", sigungu="홍천군", dong="홍천읍", admin_code="5172025000", latitude=37.6971, longitude=127.8887),
        RegionItem(sido="강원특별자치도", sigungu="홍천군", dong="서면", admin_code="5172035000", latitude=37.6586, longitude=127.6879),
    ],
    ("제주특별자치도", "제주시"): [
        RegionItem(sido="제주특별자치도", sigungu="제주시", dong="이도2동", admin_code="5011054000", latitude=33.4996, longitude=126.5312),
        RegionItem(sido="제주특별자치도", sigungu="제주시", dong="애월읍", admin_code="5011025300", latitude=33.4623, longitude=126.3288),
    ],
    ("세종특별자치시", "세종특별자치시"): [
        RegionItem(sido="세종특별자치시", sigungu="세종특별자치시", dong="조치원읍", admin_code="3611025000", latitude=36.6046, longitude=127.2983),
        RegionItem(sido="세종특별자치시", sigungu="세종특별자치시", dong="나성동", admin_code="3611057000", latitude=36.4864, longitude=127.2605),
    ],
}


def list_sidos() -> list[RegionItem]:
    rows = _catalog_rows()
    if rows:
        return [RegionItem(sido=sido) for sido in sorted({row.sido_name for row in rows})]
    return [RegionItem(sido=sido) for sido in SIDOS]


def list_sigungu(sido: str) -> list[RegionItem]:
    rows = _catalog_rows()
    if rows:
        names = sorted({row.sigungu_name for row in rows if row.sido_name == sido})
        return [RegionItem(sido=sido, sigungu=name) for name in names]
    return [RegionItem(sido=sido, sigungu=name) for name in SIGUNGU_BY_SIDO.get(sido, [])]


def list_dongs(sido: str, sigungu: str) -> list[RegionItem]:
    rows = _catalog_rows()
    if rows:
        dongs = [
            RegionItem(
                sido=row.sido_name,
                sigungu=row.sigungu_name,
                dong=row.dong_name,
                admin_code=row.administrative_code,
            )
            for row in rows
            if row.sido_name == sido and row.sigungu_name == sigungu
        ]
        if dongs:
            return sorted(dongs, key=lambda item: item.dong or "")
    return FIXTURE_DONGS.get((sido, sigungu), [])


def _catalog_rows() -> list[AdministrativeRegion]:
    try:
        with SessionLocal() as session:
            latest_month = session.scalar(
                select(AdministrativeRegion.base_month)
                .order_by(AdministrativeRegion.base_month.desc())
                .limit(1)
            )
            if not latest_month:
                return []
            return list(
                session.scalars(
                    select(AdministrativeRegion)
                    .where(AdministrativeRegion.base_month == latest_month)
                    .order_by(
                        AdministrativeRegion.sido_name,
                        AdministrativeRegion.sigungu_name,
                        AdministrativeRegion.dong_name,
                    )
                )
            )
    except Exception:
        return []
