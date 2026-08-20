"""Car export cost calculator: Korea (Encar) → Saudi Arabia."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
import streamlit as st

# Approximate conversion rates
KRW_TO_USD = 0.00072  # 1 KRW ≈ 0.00072 USD
USD_TO_SAR = 3.75  # 1 USD = 3.75 SAR

# Extra expenses in SAR
EXPENSES: dict[str, float] = {
    "commission": 2_000,
    "tax_customs": 38_000,
    "shipping": 7_800,
}

ENCAR_API = "https://api.encar.com/v1/readside/vehicle/{car_id}"
CAR_ID_RE = re.compile(r"(?:carid=|/detail/|/cars/)(\d+)", re.IGNORECASE)
HISTORY_PATH = Path(__file__).resolve().parent / "data" / "calculations.json"

TEXTS = {
    "en": {
        "page_title": "Korea → KSA Car Export Calculator",
        "title": "Car Export Cost Calculator",
        "subtitle": "Estimate total cost of importing a car from Korea to Saudi Arabia.",
        "language": "Language",
        "input_mode": "Price input method",
        "mode_manual": "Enter price manually",
        "mode_link": "Fetch from Encar link",
        "price_label": "Car price (KRW)",
        "price_help": "Examples: 90m, 69.5m, or 69500000",
        "link_label": "Encar listing URL",
        "link_help": "Paste a link like https://fem.encar.com/cars/detail/42573769",
        "fetch": "Fetch price",
        "calculate": "Calculate total",
        "rates": "Conversion rates",
        "expenses_title": "Extra expenses (SAR)",
        "commission": "Commission",
        "tax_customs": "Tax + Customs",
        "shipping": "Shipping",
        "breakdown": "Cost breakdown",
        "car_price_krw": "Car price",
        "converted_usd": "Converted (USD)",
        "converted_sar": "Converted (SAR)",
        "extra_total": "Extra expenses total",
        "total": "Total cost",
        "car_info": "Car details",
        "manufacturer": "Manufacturer",
        "model": "Model",
        "year": "Year / type",
        "mileage": "Mileage",
        "fuel": "Fuel",
        "encar_price": "Listed price",
        "error_parse": "Could not parse price. Use formats like 90m or 69500000.",
        "error_link": "Could not find a car ID in that Encar URL.",
        "error_fetch": "Failed to fetch listing from Encar.",
        "error_no_price": "Listing found, but no price was available.",
        "success_fetch": "Price fetched successfully.",
        "hint_manual": "Enter the Korean won price, then calculate.",
        "history": "Saved calculations",
        "history_empty": "No calculations saved yet.",
        "history_source": "Source",
        "history_manual": "Manual",
        "history_encar": "Encar link",
        "history_when": "When",
        "saved": "Calculation saved to project history.",
        "dir": "ltr",
    },
    "ar": {
        "page_title": "حاسبة تصدير السيارات كوريا ← السعودية",
        "title": "حاسبة تكلفة استيراد السيارات",
        "subtitle": "تقدير التكلفة الإجمالية لاستيراد سيارة من كوريا إلى السعودية.",
        "language": "اللغة",
        "input_mode": "طريقة إدخال السعر",
        "mode_manual": "إدخال السعر يدوياً",
        "mode_link": "جلب السعر من رابط إنكار",
        "price_label": "سعر السيارة (وون كوري)",
        "price_help": "أمثلة: 90m أو 69.5m أو 69500000",
        "link_label": "رابط إعلان إنكار",
        "link_help": "الصق رابطاً مثل https://fem.encar.com/cars/detail/42573769",
        "fetch": "جلب السعر",
        "calculate": "احسب الإجمالي",
        "rates": "أسعار التحويل",
        "expenses_title": "المصاريف الإضافية (ريال)",
        "commission": "عمولة",
        "tax_customs": "الضريبة + الجمارك",
        "shipping": "الشحن",
        "breakdown": "تفصيل التكلفة",
        "car_price_krw": "سعر السيارة",
        "converted_usd": "بالدولار",
        "converted_sar": "بالريال",
        "extra_total": "مجموع المصاريف الإضافية",
        "total": "التكلفة الإجمالية",
        "car_info": "بيانات السيارة",
        "manufacturer": "الشركة",
        "model": "الموديل",
        "year": "السنة / الطراز",
        "mileage": "المسافة المقطوعة",
        "fuel": "الوقود",
        "encar_price": "السعر المعروض",
        "error_parse": "تعذر قراءة السعر. استخدم صيغاً مثل 90m أو 69500000.",
        "error_link": "تعذر استخراج رقم السيارة من رابط إنكار.",
        "error_fetch": "فشل جلب بيانات الإعلان من إنكار.",
        "error_no_price": "تم العثور على الإعلان لكن السعر غير متوفر.",
        "success_fetch": "تم جلب السعر بنجاح.",
        "hint_manual": "أدخل السعر بالوون الكوري ثم احسب.",
        "history": "الحسابات المحفوظة",
        "history_empty": "لا توجد حسابات محفوظة بعد.",
        "history_source": "المصدر",
        "history_manual": "يدوي",
        "history_encar": "رابط إنكار",
        "history_when": "الوقت",
        "saved": "تم حفظ الحساب في سجل المشروع.",
        "dir": "rtl",
    },
}


def t(key: str) -> str:
    return TEXTS[st.session_state.lang][key]


def parse_won_input(value: str) -> float:
    """Convert input like '90m', '69.5m', or raw KRW into Korean won."""
    value = value.lower().strip().replace(",", "").replace(" ", "")
    if not value:
        raise ValueError("empty")

    if value.endswith("m"):
        millions = float(value[:-1])
        return millions * 1_000_000

    if value.endswith("만원") or value.endswith("man"):
        # Encar-style "만원" / shorthand
        amount = float(re.sub(r"[^\d.]", "", value))
        return amount * 10_000

    return float(value)


def calculate_total(won_value: float) -> dict[str, float]:
    usd_value = won_value * KRW_TO_USD
    sar_value = usd_value * USD_TO_SAR
    expenses_total = sum(EXPENSES.values())
    return {
        "won": won_value,
        "usd": usd_value,
        "sar": sar_value,
        "expenses_total": expenses_total,
        "total": sar_value + expenses_total,
    }


def extract_car_id(url_or_id: str) -> str | None:
    text = url_or_id.strip()
    if text.isdigit():
        return text
    match = CAR_ID_RE.search(text)
    return match.group(1) if match else None


def fetch_encar_listing(car_id: str) -> dict[str, Any]:
    response = requests.get(
        ENCAR_API.format(car_id=car_id),
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
        },
        timeout=20,
    )
    response.raise_for_status()
    data = response.json()

    advertisement = data.get("advertisement") or {}
    category = data.get("category") or {}
    spec = data.get("spec") or {}

    # Encar stores advertised price in 만원 (10,000 KRW units)
    price_manwon = advertisement.get("price")
    if price_manwon is None:
        raise ValueError("no_price")

    won_value = float(price_manwon) * 10_000
    title_parts = [
        category.get("manufacturerName"),
        category.get("modelName"),
        category.get("gradeName"),
    ]
    title = " ".join(part for part in title_parts if part)

    return {
        "car_id": car_id,
        "title": title,
        "manufacturer": category.get("manufacturerName")
        or category.get("manufacturerEnglishName")
        or "—",
        "model": category.get("modelName") or category.get("modelGroupName") or "—",
        "grade": category.get("gradeName") or category.get("gradeEnglishName") or "—",
        "year": category.get("yearMonth") or category.get("formYear") or "—",
        "mileage": spec.get("mileage"),
        "fuel": spec.get("fuelName") or "—",
        "price_manwon": float(price_manwon),
        "won": won_value,
        "raw": data,
    }


def format_number(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f}"


def load_history() -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_calculation(
    *,
    source: str,
    won_value: float,
    expenses: dict[str, float],
    listing: dict[str, Any] | None = None,
    input_value: str | None = None,
    encar_url: str | None = None,
) -> dict[str, Any]:
    usd_value = won_value * KRW_TO_USD
    sar_value = usd_value * USD_TO_SAR
    expenses_total = sum(expenses.values())
    record: dict[str, Any] = {
        "id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "input_value": input_value,
        "encar_url": encar_url,
        "car": None,
        "price_krw": won_value,
        "price_usd": round(usd_value, 2),
        "price_sar": round(sar_value, 2),
        "expenses": {
            "commission": expenses["commission"],
            "tax_customs": expenses["tax_customs"],
            "shipping": expenses["shipping"],
            "total": expenses_total,
        },
        "total_sar": round(sar_value + expenses_total, 2),
        "rates": {
            "krw_to_usd": KRW_TO_USD,
            "usd_to_sar": USD_TO_SAR,
        },
    }

    if listing:
        record["car"] = {
            "car_id": listing.get("car_id"),
            "title": listing.get("title"),
            "manufacturer": listing.get("manufacturer"),
            "model": listing.get("model"),
            "grade": listing.get("grade"),
            "year": listing.get("year"),
            "mileage": listing.get("mileage"),
            "fuel": listing.get("fuel"),
            "price_manwon": listing.get("price_manwon"),
        }

    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    history = load_history()
    history.insert(0, record)
    HISTORY_PATH.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return record


def build_result(won_value: float, expenses: dict[str, float]) -> dict[str, float]:
    usd_value = won_value * KRW_TO_USD
    sar_value = usd_value * USD_TO_SAR
    expenses_total = sum(expenses.values())
    return {
        "won": won_value,
        "usd": usd_value,
        "sar": sar_value,
        "expenses_total": expenses_total,
        "total": sar_value + expenses_total,
    }


def apply_direction_css(direction: str) -> None:
    st.markdown(
        f"""
        <style>
            .stApp {{ direction: {direction}; }}
            div[data-testid="stMetricValue"] {{ font-variant-numeric: tabular-nums; }}
            .calc-card {{
                padding: 1rem 1.1rem;
                border: 1px solid rgba(49, 51, 63, 0.16);
                border-radius: 0.75rem;
                background: rgba(250, 250, 252, 0.9);
                margin-bottom: 0.75rem;
            }}
            .total-line {{
                font-size: 1.35rem;
                font-weight: 700;
                margin-top: 0.5rem;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def init_state() -> None:
    defaults = {
        "lang": "en",
        "won_value": None,
        "listing": None,
        "manual_price": "90m",
        "encar_url": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def render_expenses_editor(lang: str) -> dict[str, float]:
    labels = TEXTS[lang]
    st.subheader(labels["expenses_title"])
    c1, c2, c3 = st.columns(3)
    with c1:
        commission = st.number_input(
            labels["commission"],
            min_value=0.0,
            value=float(EXPENSES["commission"]),
            step=100.0,
            key="exp_commission",
        )
    with c2:
        tax_customs = st.number_input(
            labels["tax_customs"],
            min_value=0.0,
            value=float(EXPENSES["tax_customs"]),
            step=100.0,
            key="exp_tax",
        )
    with c3:
        shipping = st.number_input(
            labels["shipping"],
            min_value=0.0,
            value=float(EXPENSES["shipping"]),
            step=100.0,
            key="exp_shipping",
        )
    return {
        "commission": commission,
        "tax_customs": tax_customs,
        "shipping": shipping,
    }


def render_breakdown(result: dict[str, float], expenses: dict[str, float]) -> None:
    st.subheader(t("breakdown"))
    st.markdown('<div class="calc-card">', unsafe_allow_html=True)

    m1, m2, m3 = st.columns(3)
    m1.metric(t("car_price_krw"), f"{result['won']:,.0f} KRW")
    m2.metric(t("converted_usd"), f"${format_number(result['usd'])}")
    m3.metric(t("converted_sar"), f"{format_number(result['sar'])} SAR")

    st.write(
        f"- {t('commission')}: **{format_number(expenses['commission'])} SAR**\n"
        f"- {t('tax_customs')}: **{format_number(expenses['tax_customs'])} SAR**\n"
        f"- {t('shipping')}: **{format_number(expenses['shipping'])} SAR**\n"
        f"- {t('extra_total')}: **{format_number(result['expenses_total'])} SAR**"
    )
    st.markdown(
        f'<div class="total-line">{t("total")}: {format_number(result["total"])} SAR</div>',
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)


def render_history() -> None:
    history = load_history()
    st.subheader(t("history"))
    if not history:
        st.caption(t("history_empty"))
        return

    rows = []
    for item in history:
        car = item.get("car") or {}
        car_label = car.get("title") or item.get("input_value") or "—"
        source_label = (
            t("history_manual") if item.get("source") == "manual" else t("history_encar")
        )
        rows.append(
            {
                t("history_when"): item.get("timestamp", "")[:19].replace("T", " ") + " UTC",
                t("history_source"): source_label,
                t("car_info"): car_label,
                t("car_price_krw"): f"{item.get('price_krw', 0):,.0f} KRW",
                t("total"): f"{item.get('total_sar', 0):,.2f} SAR",
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(str(HISTORY_PATH))


def main() -> None:
    st.set_page_config(
        page_title="Korea → KSA Car Export Calculator",
        page_icon="🚗",
        layout="centered",
    )
    init_state()

    lang = st.sidebar.radio(
        TEXTS[st.session_state.lang]["language"],
        options=["en", "ar"],
        format_func=lambda code: "English" if code == "en" else "العربية",
        horizontal=True,
        key="lang",
    )
    apply_direction_css(TEXTS[lang]["dir"])

    st.title(t("title"))
    st.caption(t("subtitle"))

    with st.sidebar:
        st.markdown(f"### {t('rates')}")
        st.write(f"1 KRW ≈ **{KRW_TO_USD}** USD")
        st.write(f"1 USD = **{USD_TO_SAR}** SAR")

    expenses = render_expenses_editor(lang)

    mode = st.radio(
        t("input_mode"),
        options=["manual", "link"],
        format_func=lambda m: t("mode_manual") if m == "manual" else t("mode_link"),
        horizontal=True,
    )

    won_value: float | None = None

    if mode == "manual":
        st.info(t("hint_manual"))
        price_text = st.text_input(
            t("price_label"),
            value=st.session_state.manual_price,
            help=t("price_help"),
            key="manual_price_input",
        )
        if st.button(t("calculate"), type="primary", use_container_width=True):
            try:
                won_value = parse_won_input(price_text)
                st.session_state.won_value = won_value
                st.session_state.listing = None
                st.session_state.manual_price = price_text
                save_calculation(
                    source="manual",
                    won_value=won_value,
                    expenses=expenses,
                    input_value=price_text,
                )
                st.success(t("saved"))
            except Exception:
                st.error(t("error_parse"))
                st.session_state.won_value = None
    else:
        url = st.text_input(
            t("link_label"),
            value=st.session_state.encar_url,
            help=t("link_help"),
            key="encar_url_input",
            placeholder="https://fem.encar.com/cars/detail/42573769",
        )
        if st.button(t("fetch"), type="primary", use_container_width=True):
            car_id = extract_car_id(url)
            if not car_id:
                st.error(t("error_link"))
                st.session_state.won_value = None
                st.session_state.listing = None
            else:
                try:
                    listing = fetch_encar_listing(car_id)
                    # Drop bulky raw payload before keeping in session / history
                    listing_for_store = {k: v for k, v in listing.items() if k != "raw"}
                    st.session_state.listing = listing_for_store
                    st.session_state.won_value = listing["won"]
                    st.session_state.encar_url = url
                    save_calculation(
                        source="encar",
                        won_value=listing["won"],
                        expenses=expenses,
                        listing=listing_for_store,
                        encar_url=url,
                        input_value=car_id,
                    )
                    st.success(f"{t('success_fetch')} {t('saved')}")
                except ValueError:
                    st.error(t("error_no_price"))
                    st.session_state.won_value = None
                    st.session_state.listing = None
                except Exception:
                    st.error(t("error_fetch"))
                    st.session_state.won_value = None
                    st.session_state.listing = None

    won_value = st.session_state.won_value
    listing = st.session_state.listing

    if listing:
        st.subheader(t("car_info"))
        c1, c2 = st.columns(2)
        with c1:
            st.write(f"**{t('manufacturer')}:** {listing['manufacturer']}")
            st.write(f"**{t('model')}:** {listing['model']} {listing['grade']}".strip())
            st.write(f"**{t('year')}:** {listing['year']}")
        with c2:
            mileage = listing.get("mileage")
            mileage_text = f"{mileage:,} km" if isinstance(mileage, int) else "—"
            st.write(f"**{t('mileage')}:** {mileage_text}")
            st.write(f"**{t('fuel')}:** {listing['fuel']}")
            st.write(
                f"**{t('encar_price')}:** {listing['price_manwon']:,.0f}만원 "
                f"({listing['won']:,.0f} KRW)"
            )

    if won_value is not None:
        result = build_result(won_value, expenses)
        render_breakdown(result, expenses)

    st.divider()
    render_history()


if __name__ == "__main__":
    main()
