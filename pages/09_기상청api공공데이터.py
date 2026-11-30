
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

# ==========================================
# 1. 기본 설정
# ==========================================

st.set_page_config(
    page_title="전국 날씨 예보",
    page_icon="🌤️",
    layout="wide"
)

KST = ZoneInfo("Asia/Seoul")

API_URL = (
    "https://apis.data.go.kr/1360000/"
    "VilageFcstInfoService_2.0/getVilageFcst"
)

# 전국 주요 도시의 기상청 격자 좌표
CITIES = {
    "서울": (60, 127),
    "부산": (98, 76),
    "대구": (89, 90),
    "인천": (55, 124),
    "광주": (58, 74),
    "대전": (67, 100),
    "울산": (102, 84),
    "세종": (66, 103),
    "수원": (60, 121),
    "춘천": (73, 134),
    "강릉": (92, 131),
    "청주": (69, 106),
    "전주": (63, 89),
    "목포": (50, 67),
    "포항": (102, 94),
    "창원": (90, 77),
    "제주": (52, 38),
}

# 기상청 발표 시각
BASE_TIMES = [2, 5, 8, 11, 14, 17, 20, 23]

# 예보 항목
CATEGORY_NAMES = {
    "TMP": "기온",
    "SKY": "하늘상태",
    "PTY": "강수형태",
    "POP": "강수확률",
    "PCP": "강수량",
    "REH": "습도",
    "WSD": "풍속",
}


# ==========================================
# 2. 날씨 표현 함수
# ==========================================

def get_weather(pty, sky):

    pty = str(pty)
    sky = str(sky)

    # 강수 형태 우선 확인
    if pty == "1":
        return "🌧️", "비"

    elif pty == "2":
        return "🌨️", "비/눈"

    elif pty == "3":
        return "❄️", "눈"

    elif pty == "4":
        return "🌦️", "소나기"

    elif pty == "5":
        return "🌦️", "빗방울"

    elif pty == "6":
        return "🌨️", "빗방울/눈날림"

    elif pty == "7":
        return "❄️", "눈날림"

    # 강수가 없을 때 하늘 상태 확인
    if sky == "1":
        return "☀️", "맑음"

    elif sky == "3":
        return "⛅", "구름 많음"

    elif sky == "4":
        return "☁️", "흐림"

    return "🌤️", "정보 없음"


def safe_float(value):

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def format_number(value, unit=""):

    number = safe_float(value)

    if number is None:
        return "정보 없음"

    return f"{number:g}{unit}"


def format_precipitation(value):

    if value is None:
        return "정보 없음"

    value = str(value).strip()

    if value in ["강수없음", "0", "0.0"]:
        return "0 mm"

    return value if "mm" in value else f"{value} mm"


# ==========================================
# 3. 최신 예보 발표 시각 계산
# ==========================================

def get_latest_base_time():

    now = datetime.now(KST)

    for hour in reversed(BASE_TIMES):

        base_datetime = now.replace(
            hour=hour,
            minute=10,
            second=0,
            microsecond=0
        )

        if now >= base_datetime:

            return (
                base_datetime.strftime("%Y%m%d"),
                f"{hour:02d}00"
            )

    # 새벽 2시 발표 전에는 전날 23시 자료 사용
    yesterday = now.date() - timedelta(days=1)

    return yesterday.strftime("%Y%m%d"), "2300"


# ==========================================
# 4. 기상청 API 데이터 요청
# ==========================================

@st.cache_data(ttl=600, show_spinner=False)
def get_forecast(city, api_key, refresh_id):

    nx, ny = CITIES[city]

    base_date, base_time = get_latest_base_time()

    params = {
        "serviceKey": api_key,
        "pageNo": 1,
        "numOfRows": 1000,
        "dataType": "JSON",
        "base_date": base_date,
        "base_time": base_time,
        "nx": nx,
        "ny": ny,
    }

    try:

        response = requests.get(
            API_URL,
            params=params,
            timeout=20
        )

        response.raise_for_status()

        result = response.json()

        header = (
            result.get("response", {})
            .get("header", {})
        )

        result_code = header.get("resultCode")

        if result_code != "00":
            raise ValueError(
                header.get("resultMsg", "기상청 API 오류")
            )

        items = (
            result.get("response", {})
            .get("body", {})
            .get("items", {})
            .get("item", [])
        )

        if not items:
            raise ValueError("예보 데이터가 없습니다.")

        return items, base_date, base_time

    except requests.exceptions.Timeout:
        raise ValueError("기상청 서버 응답 시간이 초과되었습니다.")

    except requests.exceptions.RequestException as e:
        raise ValueError(f"API 통신 오류: {e}")

    except ValueError:
        raise

    except Exception as e:
        raise ValueError(f"데이터 처리 오류: {e}")


# ==========================================
# 5. 데이터 정리
# ==========================================

def organize_forecast(items):

    data = {}

    for item in items:

        forecast_date = item["fcstDate"]
        forecast_time = item["fcstTime"]
        category = item["category"]
        value = item["fcstValue"]

        key = (forecast_date, forecast_time)

        if key not in data:
            data[key] = {}

        data[key][category] = value

    return data


# ==========================================
# 6. 시간대별 예보 선택
# ==========================================

TIME_SLOTS = {
    "아침": 8,
    "정오": 12,
    "저녁": 18,
}


def get_nearest_forecast(data, target_date, target_hour):

    date_key = target_date.strftime("%Y%m%d")

    candidates = []

    for (forecast_date, forecast_time), values in data.items():

        if forecast_date != date_key:
            continue

        hour = int(forecast_time[:2])

        # 해당 시간대 주변의 예보만 선택
        if abs(hour - target_hour) <= 3:
            candidates.append(
                (abs(hour - target_hour), forecast_time, values)
            )

    if not candidates:
        return None

    candidates.sort(key=lambda x: (x[0], x[1]))

    return candidates[0][2], candidates[0][1]


# ==========================================
# 7. 화면 디자인
# ==========================================

st.title("🌤️ 전국 날씨 예보")
st.caption("기상청 단기예보 API 기반 실시간 날씨 대시보드")

st.divider()

# API 키 확인
try:
    API_KEY = st.secrets["kma_api"]
except Exception:
    st.error(
        "API 키를 찾을 수 없습니다. "
        "Streamlit Secrets에 kma_api를 등록해 주세요."
    )
    st.stop()


# ==========================================
# 8. 지역 선택 및 새로고침
# ==========================================

col1, col2 = st.columns([3, 1])

with col1:

    selected_city = st.selectbox(
        "📍 날씨를 확인할 지역",
        list(CITIES.keys()),
        index=0
    )

with col2:

    st.write("")
    st.write("")

    refresh = st.button(
        "🔄 날씨 새로고침",
        use_container_width=True
    )

if refresh:
    st.cache_data.clear()

st.divider()


# ==========================================
# 9. 날씨 데이터 불러오기
# ==========================================

try:

    with st.spinner(
        f"{selected_city} 날씨 정보를 불러오는 중입니다..."
    ):

        items, base_date, base_time = get_forecast(
            selected_city,
            API_KEY,
            0
        )

    forecast_data = organize_forecast(items)

except Exception as e:

    st.error(f"날씨 정보를 불러오지 못했습니다.\n\n{e}")

    st.info(
        "API 키, 활용 승인 상태, 인터넷 연결 및 "
        "기상청 API 응답을 확인해 주세요."
    )

    st.stop()


now = datetime.now(KST)
today = now.date()

st.caption(
    f"📡 예보 발표 기준: "
    f"{base_date[:4]}-{base_date[4:6]}-{base_date[6:]} "
    f"{base_time[:2]}시"
)


# ==========================================
# 10. 오늘의 대표 날씨
# ==========================================

today_key = today.strftime("%Y%m%d")

today_records = []

for (forecast_date, forecast_time), values in forecast_data.items():

    if forecast_date == today_key and "TMP" in values:

        hour = int(forecast_time[:2])

        today_records.append(
            (abs(hour - now.hour), forecast_time, values)
        )

today_records.sort(key=lambda x: (x[0], x[1]))

st.subheader(f"📍 {selected_city} 오늘의 날씨")

if today_records:

    _, current_time, current_weather = today_records[0]

    icon, weather_text = get_weather(
        current_weather.get("PTY", "0"),
        current_weather.get("SKY", "")
    )

    temperature = current_weather.get("TMP")

    temperatures = []

    for (forecast_date, forecast_time), values in forecast_data.items():

        if forecast_date == today_key and "TMP" in values:

            temp = safe_float(values["TMP"])

            if temp is not None:
                temperatures.append(temp)

    col1, col2 = st.columns([2, 1])

    with col1:

        st.markdown(
            f"<div style='font-size:76px; font-weight:700;'>"
            f"{format_number(temperature, '°C')}"
            f"</div>",
            unsafe_allow_html=True
        )

        st.markdown(
            f"<div style='font-size:27px;'>"
            f"{icon} {weather_text}"
            f"</div>",
            unsafe_allow_html=True
        )

        st.caption(
            f"가장 가까운 예보 시각: "
            f"{current_time[:2]}:{current_time[2:]}"
        )

    with col2:

        if temperatures:

            st.metric(
                "오늘 최고 기온",
                f"{max(temperatures):g} °C"
            )

            st.metric(
                "오늘 최저 기온",
                f"{min(temperatures):g} °C"
            )

else:

    st.warning("오늘의 기온 예보 데이터가 없습니다.")


st.divider()


# ==========================================
# 11. 3일간 아침 / 정오 / 저녁 예보
# ==========================================

st.subheader("📅 3일간 시간대별 날씨 예보")

st.caption(
    "아침 08시 · 정오 12시 · 저녁 18시 기준의 "
    "가장 가까운 시간별 예보입니다."
)

forecast_dates = [
    today + timedelta(days=i)
    for i in range(3)
]

for forecast_day in forecast_dates:

    st.markdown(
        f"### {forecast_day.strftime('%m월 %d일')} "
        f"({['월','화','수','목','금','토','일'][forecast_day.weekday()]})"
    )

    columns = st.columns(3)

    for col, (slot_name, target_hour) in zip(
        columns,
        TIME_SLOTS.items()
    ):

        with col:

            st.markdown(
                f"**{slot_name} ({target_hour:02d}:00)**"
            )

            result = get_nearest_forecast(
                forecast_data,
                forecast_day,
                target_hour
            )

            if result is None:

                st.info("예보 정보 없음")
                continue

            values, actual_time = result

            icon, weather_text = get_weather(
                values.get("PTY", "0"),
                values.get("SKY", "")
            )

            temp = values.get("TMP")
            pop = values.get("POP")
            pcp = values.get("PCP")
            reh = values.get("REH")
            wsd = values.get("WSD")

            with st.container(border=True):

                st.markdown(
                    f"<div style='text-align:center;'>"
                    f"<div style='font-size:38px;'>{icon}</div>"
                    f"<div style='font-size:25px; font-weight:700;'>"
                    f"{format_number(temp, '°C')}"
                    f"</div>"
                    f"<div style='font-size:16px;'>"
                    f"{weather_text}"
                    f"</div>"
                    f"</div>",
                    unsafe_allow_html=True
                )

                st.divider()

                st.caption(
                    f"예보 시각: {actual_time[:2]}:{actual_time[2:]}"
                )

                st.write(
                    f"🌧️ 강수확률: {format_number(pop, '%')}"
                )

                st.write(
                    f"💧 강수량: {format_precipitation(pcp)}"
                )

                st.write(
                    f"💦 습도: {format_number(reh, '%')}"
                )

                st.write(
                    f"💨 풍속: {format_number(wsd, ' m/s')}"
                )

    st.divider()


# ==========================================
# 12. 데이터 출처
# ==========================================

st.caption(
    "데이터 출처: 기상청 단기예보 조회서비스 "
    "| 공공데이터포털"
)

st.caption(
    "본 서비스는 기상청 예보 자료를 제공하며 "
    "실제 관측값과 차이가 있을 수 있습니다."
)

st.caption(
    f"마지막 화면 조회 시각: {now.strftime('%Y-%m-%d %H:%M:%S')}"
)
