"""気象庁の予報を地域ごとに表示する、Fletの天気予報アプリ。"""

# 通信中も画面の更新を続けられるよう、非同期処理を使う。
import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Fletで画面を作り、httpxで気象庁のAPIにアクセスする。
import flet as ft
import httpx

# APIの共通URL、画像フォルダ、日本時間を設定する。
BASE_URL = "https://www.jma.go.jp/bosai"
SOURCE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = SOURCE_DIR / "assets"
JST = ZoneInfo("Asia/Tokyo")

# 気象庁の天気予報ページの TELOPS から確認した名称・昼用画像の対応表。
with (SOURCE_DIR / "weather_codes.json").open(encoding="utf-8") as file:
    WEATHER_CODES = json.load(file)

# 同じ予報ファイルを共有する地域は、公式ページの getPathCode の対応を使う。
with (SOURCE_DIR / "forecast_paths.json").open(encoding="utf-8") as file:
    FORECAST_PATHS = json.load(file)


# 指定したAPIからJSONを取得する共通処理。通信の待ち時間は10秒にする。
def get_json(path):
    response = httpx.get(f"{BASE_URL}/{path}", timeout=10, follow_redirects=True)
    # HTTPエラーを例外として通知し、呼び出し元でエラー表示できるようにする。
    response.raise_for_status()
    # JSONの文字列を、Pythonで扱える辞書やリストに変換する。
    return response.json()


# 地方・県などの地域一覧と、地域同士の親子関係を取得する。
def get_area_data():
    # 地方と地域の親子関係はAPIから取得する。
    data = get_json("common/const/area.json")
    if not isinstance(data, dict) or not data.get("centers") or not data.get("offices"):
        raise ValueError("地域一覧がありません")
    return data


# 選択した地域コードから予報データのURLを組み立てる。
def get_weather_data(area_code):
    path_code = FORECAST_PATHS.get(area_code, area_code)
    return get_json(f"forecast/data/forecast/{path_code}.json")


# 天気コードに対応する、assets内の画像の相対パスを返す。
def get_weather_icon(weather_code):
    # 完全一致する画像を優先し、なければ気象庁の対応表で既存画像を探す。
    code = str(weather_code)
    filename = f"{code}.svg"
    if code not in WEATHER_CODES:
        return None
    if not (ASSETS_DIR / "weather" / filename).is_file():
        filename = WEATHER_CODES[code]["icon"]
    if (ASSETS_DIR / "weather" / filename).is_file():
        return f"weather/{filename}"
    return None


# APIの日時文字列を、日本時間のdatetime型に変換する。
def read_datetime(value):
    return datetime.fromisoformat(value).astimezone(JST)


# 短期予報と週間予報から、画面表示に必要なデータを取り出す。
def parse_weather_data(data, short_areas, week_areas):
    """地域・地点のコードで対応付け、日付をキーに短期・週間予報を統合する。"""
    if not isinstance(data, list):
        raise ValueError("予報データの形式が不正です")

    # 日付をキーに予報を保存し、発表元・予報区・気温地点も記録する。
    days = {}
    sources = []
    targets = []
    stations = []
    today = datetime.now(JST).date()
    primary_area = short_areas[0]["class10"] if short_areas else None

    for report in data:
        series_list = report.get("timeSeries", [])
        # 複数の時系列から、天気コードを含むものを最初に探す。
        weather_series = next(
            (series for series in series_list
             if any("weatherCodes" in area for area in series.get("areas", []))),
            None,
        )
        if weather_series is None:
            continue
        weather_areas = weather_series.get("areas", [])
        if not weather_areas:
            continue

        # tempsMin/tempsMaxを持つ系列は週間予報。それ以外は短期予報。
        weekly = any(
            "tempsMin" in area or "tempsMax" in area
            for series in series_list for area in series.get("areas", [])
        )
        if weekly:
            # 週間の予報区と気温地点も、気象庁の地域対応表で選ぶ。
            mapping = next(
                (item for item in week_areas
                 if item.get("srf") == primary_area
                 and any(area["area"]["code"] == item["week"] for area in weather_areas)),
                None,
            )
            weather_code = mapping["week"] if mapping else None
            station_codes = [mapping["amedas"]] if mapping else []
        else:
            mapping = next(
                (item for item in short_areas
                 if any(area["area"]["code"] == item["class10"] for area in weather_areas)),
                None,
            )
            weather_code = mapping["class10"] if mapping else weather_areas[0]["area"]["code"]
            station_codes = mapping["amedas"] if mapping else []

        # 対応表がないときは天気だけを表示し、別地域の気温を流用しない。
        weather_area = next(
            (area for area in weather_areas if area["area"]["code"] == weather_code),
            weather_areas[0],
        )
        weather_code = weather_area["area"]["code"]
        target = weather_area["area"]["name"]
        targets.append(f"{'週間' if weekly else '短期'}：{target}")
        issued = read_datetime(report["reportDatetime"])
        source = f"{report.get('publishingOffice', '--')}　{issued:%Y/%m/%d %H:%M} 発表（日本時間）"
        if source not in sources:
            sources.append(source)

        # 先に日付ごとの天気を作成する。重複日は短期予報を優先する。
        for index, (time, code) in enumerate(zip(
            weather_series.get("timeDefines", []), weather_area.get("weatherCodes", [])
        )):
            date = read_datetime(time).date()
            if date < today:
                continue
            name = WEATHER_CODES.get(str(code), {}).get("name", "名称不明")
            # 詳しい天気の文章があれば、コード対応表の名称より優先する。
            names = weather_area.get("weathers", [])
            if index < len(names) and names[index]:
                name = names[index].replace("　", " ")
            if date not in days:
                days[date] = {
                    "date": date, "code": str(code), "name": name, "target": target,
                    "minimum": "", "maximum": "", "station": "", "pops": [],
                }
            elif not weekly:
                days[date].update(code=str(code), name=name, target=target)

        for series in series_list:
            times = series.get("timeDefines", [])
            # 降水確率も同じ予報区のコードで探す。
            rain_area = next(
                (area for area in series.get("areas", [])
                 if area["area"]["code"] == weather_code and "pops" in area),
                None,
            )
            if rain_area:
                for time, pop in zip(times, rain_area["pops"]):
                    start = read_datetime(time)
                    day = days.get(start.date())
                    if day is None or pop in ("", None):
                        continue
                    if weekly:
                        if not day["pops"]:
                            day["pops"] = [f"終日 {pop}%"]
                    else:
                        end = start + timedelta(hours=6)
                        # 短期予報の降水確率は、6時間ごとの時間帯と一緒に表示する。
                        day["pops"].append(f"{start:%H}–{24 if end.date() != start.date() else end.hour:02d}時 {pop}%")

            # 配列の位置ではなく、対応表のアメダス地点コードで気温を選ぶ。
            temperature = next(
                (area for area in series.get("areas", [])
                 if area["area"]["code"] in station_codes
                 and any(key in area for key in ("temps", "tempsMin", "tempsMax"))),
                None,
            )
            if temperature is None:
                continue
            station = temperature["area"]["name"]
            if station not in stations:
                stations.append(station)

            for index, time in enumerate(times):
                forecast_time = read_datetime(time)
                day = days.get(forecast_time.date())
                if day is None:
                    continue
                if weekly:
                    values = (
                        ("minimum", temperature.get("tempsMin", [])),
                        ("maximum", temperature.get("tempsMax", [])),
                    )
                else:
                    # 00時は翌朝の最低、09時は日中の最高。
                    # 発表当日の00時の値は全日最高の場合があるので最低には使わない。
                    if forecast_time.hour == 0 and forecast_time.date() > issued.date():
                        key = "minimum"
                    elif forecast_time.hour == 9:
                        key = "maximum"
                    else:
                        continue
                    values = ((key, temperature.get("temps", [])),)

                for key, temperatures in values:
                    if index < len(temperatures) and temperatures[index] not in ("", None):
                        # 週間の値は短期で得られた値がない場合だけ使う。
                        if not weekly or day[key] == "":
                            day[key] = str(temperatures[index])
                            day["station"] = station

    return {
        "days": [days[date] for date in sorted(days)],
        "sources": sources, "targets": targets, "stations": stations,
    }


# 表示用の地方分類を作り、山口県を中国地方にまとめる。
def get_display_area_groups(area_data):
    # APIの地域情報をコピーし、表示用に山口県を中国地方へ移す。
    groups = {
        code: {**center, "children": list(center.get("children", []))}
        for code, center in area_data["centers"].items()
    }
    yamaguchi = next(
        (code for code, office in area_data["offices"].items()
         if office["name"] == "山口県"),
        None,
    )
    chugoku = next(
        (group for group in groups.values() if group["name"].startswith("中国地方")),
        None,
    )
    if yamaguchi and chugoku:
        for group in groups.values():
            if yamaguchi in group["children"]:
                group["children"].remove(yamaguchi)
            if group["name"].startswith("九州北部地方"):
                group["name"] = group["name"].split("（")[0]
        chugoku["children"].append(yamaguchi)
        chugoku["name"] = chugoku["name"].split("（")[0]
    return groups


# 左に地方一覧、右に選んだ地方の県・地域一覧を作る。
def create_area_list(area_data, on_select):
    groups = get_display_area_groups(area_data)
    offices = area_data["offices"]
    group_list = ft.ListView(width=210, spacing=4)
    region_title = ft.Text(size=18, color="#183D56", weight=ft.FontWeight.BOLD)
    prefectures = ft.ListView(expand=True)

    # 選んだ地方の見出しと、右側の県・地域のカードを入れ替える。
    def show_group(group):
        region_title.value = group["name"]
        # 選んだ地方の県・地域を右側に並べる。
        prefectures.controls = [ft.ResponsiveRow(
            spacing=8, run_spacing=8,
            controls=[
                ft.Container(
                    col={"xs": 12, "md": 6, "xl": 4},
                    bgcolor="white", border_radius=12,
                    content=ft.ListTile(
                        title=ft.Text(offices[code]["name"], size=15, color="#183D56"),
                        subtitle=ft.Text(code, size=12, color="#617E91"),
                        data=code, on_click=on_select,
                    ),
                )
                for code in group["children"] if code in offices
            ],
        )]

    # クリックした地方を強調し、表示中の県・地域一覧を更新する。
    def select_group(event):
        for tile in group_list.controls:
            tile.selected = tile.data == event.control.data
        show_group(groups[event.control.data])
        selector.update()

    for code, group in groups.items():
        group_list.controls.append(ft.ListTile(
            title=ft.Text(group["name"], size=14),
            data=code, on_click=select_group,
            selected=not group_list.controls,
            selected_tile_color="#CBDFEF", selected_color="#183D56",
            shape=ft.RoundedRectangleBorder(radius=12),
        ))
    if groups:
        show_group(next(iter(groups.values())))
    # 地方と県の一覧を左右それぞれ独立してスクロールできる。
    selector = ft.Row(
        height=320, spacing=18, vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        controls=[
            group_list,
            ft.Container(
                expand=True, padding=12,
                content=ft.Column(controls=[region_title, prefectures], spacing=12),
            ),
        ],
    )
    return selector


# 1日分の日付・天気・気温・降水確率をカードにまとめる。
def create_weather_card(day):
    date = day["date"]
    # weekday()は月曜日を0、日曜日を6として返す。
    weekday = "月火水木金土日"[date.weekday()]
    icon = get_weather_icon(day["code"])
    image = ft.Text("画像なし", color="#607D8B")
    if icon:
        image = ft.Image(
            src=icon, width=100, height=70,
            error_content=ft.Text("画像を表示できません"),
            semantics_label=day["name"],
        )
    return ft.Container(
        # 12列を基準に、画面が広いほど1行に並ぶカードの数を増やす。
        col={"xs": 12, "sm": 6, "lg": 4, "xl": 3},
        content=ft.Container(
            bgcolor="white", border_radius=16, padding=18,
            content=ft.Column(
                controls=[
                    ft.Text(f"{date:%m/%d}（{weekday}）", size=20, weight=ft.FontWeight.BOLD),
                    image,
                    ft.Text(day["name"], size=16),
                    ft.Row(
                        controls=[
                            ft.Text(f"最低 {day['minimum'] or '--'}℃", color="#1565C0"),
                            ft.Text(f"最高 {day['maximum'] or '--'}℃", color="#C62828"),
                        ], wrap=True,
                    ),
                    ft.Text("降水確率\n" + ("\n".join(day["pops"]) or "--"), size=13),
                    ft.Divider(),
                    ft.Text(f"天気コード {day['code']}\n予報区 {day['target']}\n気温地点 {day['station'] or '--'}", size=12),
                ], spacing=10,
            ),
        ),
    )


# 表示位置だけを指定する。地域名・地域コード・予報はAPIから取得する。
MAP_POSITIONS = {
    "010100": (470, 25), "010200": (535, 200),
    "010300": (520, 315), "010400": (450, 435),
    "010500": (280, 190), "010600": (330, 550),
    "010700": (130, 285), "010800": (145, 445),
    "010900": (5, 375), "011000": (5, 490),
    "011100": (5, 610),
}


# 全国マップに載せる代表地域を、地方ごとに1つ選ぶ。
def get_representative_areas(area_data):
    regions = []
    offices = area_data["offices"]
    for center_code, center in get_display_area_groups(area_data).items():
        children = [code for code in center.get("children", []) if code in offices]
        if not children:
            continue
        # 管区気象台などがある地域を、その地方の代表として選ぶ。
        code = next(
            (code for code in children
             if offices[code].get("officeName") == center.get("officeName")),
            children[0],
        )
        regions.append({
            "center_code": center_code, "name": center["name"], "code": code,
        })
    return regions


# 天気画像を指定サイズで表示し、画像がない場合は文字で案内する。
def create_weather_image(day, width=80, height=60):
    icon = get_weather_icon(day["code"])
    if icon:
        return ft.Image(
            src=icon, width=width, height=height,
            fit=ft.BoxFit.CONTAIN, semantics_label=day["name"],
            error_content=ft.Text("画像なし", size=12),
        )
    return ft.Text("画像なし", size=12, color="#617E91")


# 地図の上に重ねる、地点名・天気画像・気温のラベルを作る。
def create_map_marker(region, day, scale, selected, on_select):
    # 地図の幅と同じ比率で位置・サイズを調整し、重なりを防ぐ。
    x, y = MAP_POSITIONS[region["center_code"]]
    label = day["station"] or day["target"] if day else region["name"]
    content = [ft.Text(label, size=14 * scale, weight=ft.FontWeight.BOLD, max_lines=1)]
    if day:
        content.append(ft.Row(
            controls=[
                create_weather_image(day, 36 * scale, 28 * scale),
                ft.Column(
                    controls=[
                        ft.Text(f"高 {day['maximum'] or '--'}°", size=12 * scale, color="#C55445"),
                        ft.Text(f"低 {day['minimum'] or '--'}°", size=12 * scale, color="#2570AC"),
                    ], spacing=0,
                ),
            ], spacing=4 * scale,
        ))
    else:
        content.append(ft.Text("予報なし", size=12 * scale, color="#617E91"))
    return ft.Container(
        left=x * scale, top=y * scale, width=130 * scale, height=87 * scale,
        padding=8 * scale, border_radius=14 * scale, bgcolor="white",
        border=ft.Border.all(2 if selected else 1, "#438CCD" if selected else "#D4E5F0"),
        content=ft.Column(controls=content, spacing=3 * scale),
        data=region["code"], on_click=on_select,
        tooltip=f"{region['name']}の代表地域を表示",
    )


# 画面の部品とイベント処理を用意し、起動時に地域情報を取得する。
async def main(page: ft.Page):
    page.title = "日本の天気"
    page.window.width = 1280
    page.window.height = 900
    page.window.min_width = 720
    page.window.min_height = 600
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed="#4A86B5", font_family="Hiragino Sans")
    page.padding = 0
    page.bgcolor = "#EDF6FC"

    area_data = {}
    short_areas = {}
    week_areas = {}
    representatives = []
    # 取得した予報を地域コードごとに保存し、地域切替時にも利用する。
    forecasts = {}
    selected_code = None
    busy = False
    map_width = 720
    map_date = datetime.now(JST).date() + timedelta(days=1)

    updated = ft.Text("地域一覧を取得しています", size=13, color="#617E91")
    message = ft.Text("", size=14, color="#617E91")
    progress = ft.ProgressRing(width=20, height=20, stroke_width=2, visible=True)
    status_row = ft.Row(controls=[progress, message], spacing=10)
    menu = ft.Container(height=320)
    region_rows = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=350)
    map_stack = ft.Stack(height=720)
    detail = ft.Container(padding=24, border_radius=24, bgcolor="#E5F3F3")
    region_title = ft.Text("地域を選択してください", size=24, weight=ft.FontWeight.BOLD, color="#183D56")
    details = ft.Text("", size=12, color="#617E91")
    cards = ft.ResponsiveRow(spacing=14, run_spacing=14)

    # 保存した予報から、全国マップの表示日と一致する日を探す。
    # 全国マップと地方別一覧は、map_dateに設定した翌日の予報を表示する。
    def overview_day(code):
        result = forecasts.get(code, {})
        return next((day for day in result.get("days", []) if day["date"] == map_date), None)

    # 選択地域の詳細パネルと、画面下部の週間予報を更新する。
    def show_selected():
        code = selected_code
        if code is None:
            return
        result = forecasts.get(code, {})
        region_title.value = f"{area_data['offices'][code]['name']} の週間予報"
        details.value = "\n".join(result.get("targets", []) + result.get("sources", []))
        cards.controls = [create_weather_card(day) for day in result.get("days", [])]
        day = overview_day(code)
        if day is None and result.get("days"):
            day = result["days"][0]
        if day is None:
            detail.content = ft.Column(controls=[
                ft.Text(area_data["offices"][code]["name"], size=24, weight=ft.FontWeight.BOLD),
                ft.Text("天気情報を取得できません。最新にするボタンで再試行できます。"),
            ])
            return
        detail.content = ft.Column(
            controls=[
                ft.Text(f"{day['date']:%m月%d日} の予報", color="#617E91", size=13),
                ft.Text(day["station"] or area_data["offices"][code]["name"],
                        size=32, weight=ft.FontWeight.BOLD, color="#183D56"),
                ft.Row(controls=[
                    create_weather_image(day, 90, 70),
                    ft.Column(controls=[
                        ft.Text("最高気温", size=12, color="#617E91"),
                        ft.Text(f"{day['maximum'] or '--'}°", size=52,
                                color="#183D56", weight=ft.FontWeight.BOLD),
                    ], spacing=0),
                ], spacing=18),
                ft.Text(day["name"], size=18, color="#183D56", weight=ft.FontWeight.BOLD),
                ft.Row(controls=[
                    ft.Container(
                        expand=True, padding=14, border_radius=16, bgcolor="#F8FCFC",
                        content=ft.Column(controls=[
                            ft.Text("最低気温", size=12, color="#617E91"),
                            ft.Text(f"{day['minimum'] or '--'}℃", size=22, color="#2570AC"),
                        ]),
                    ),
                    ft.Container(
                        expand=True, padding=14, border_radius=16, bgcolor="#F8FCFC",
                        content=ft.Column(controls=[
                            ft.Text("最高気温", size=12, color="#617E91"),
                            ft.Text(f"{day['maximum'] or '--'}℃", size=22, color="#C55445"),
                        ]),
                    ),
                ]),
                ft.Text("降水確率　" + (" / ".join(day["pops"]) or "--"), size=12, color="#617E91"),
                ft.Text(f"予報区 {day['target']} / 気温地点 {day['station'] or '--'}",
                        size=12, color="#617E91"),
            ], spacing=14,
        )

    # 地図上の天気ラベルと、右側の地方別一覧を作り直す。
    def render_overview():
        scale = map_width / 720
        map_stack.controls = [
            ft.Image(
                src="日本列島.png", left=50 * scale, top=30 * scale,
                width=620 * scale, height=620 * scale, fit=ft.BoxFit.CONTAIN,
                semantics_label="日本列島の地図",
                error_content=ft.Text("日本地図を表示できません"),
            )
        ]
        region_rows.controls = []
        for region in representatives:
            day = overview_day(region["code"])
            selected = region["code"] == selected_code
            if region["center_code"] in MAP_POSITIONS:
                map_stack.controls.append(
                    create_map_marker(region, day, scale, selected, select_area)
                )
            label = day["station"] or day["target"] if day else "予報を取得できません"
            region_rows.controls.append(ft.Container(
                padding=10, border_radius=16, bgcolor="#F0F8FE" if selected else "white",
                border=ft.Border.all(1, "#78AADE" if selected else "#EDF4F9"),
                data=region["code"], on_click=select_area,
                content=ft.Row(controls=[
                    create_weather_image(day, 38, 32) if day else ft.Text("--"),
                    ft.Column(
                        expand=True, spacing=2,
                        controls=[
                            ft.Text(region["name"], size=13, color="#183D56",
                                    weight=ft.FontWeight.BOLD),
                            ft.Text(label, size=12, color="#617E91"),
                        ],
                    ),
                    ft.Text(f"{day['maximum'] or '--'}°" if day else "--",
                            size=19, color="#183D56", weight=ft.FontWeight.BOLD),
                ], spacing=10),
            ))

    # 地図の表示幅が変わったら、画像とラベルの位置・サイズを調整する。
    def resize_map(event):
        nonlocal map_width
        if event.width <= 0 or abs(event.width - map_width) < 1:
            return
        map_width = event.width
        map_surface.height = map_width
        map_stack.height = map_width
        render_overview()
        page.update()

    # 通信を別のスレッドで実行し、取得したJSONを表示用に整理する。
    async def fetch_forecast(code):
        data = await asyncio.to_thread(get_weather_data, code)
        return parse_weather_data(data, short_areas.get(code, []), week_areas.get(code, []))

    # 通信中は読み込み表示を出し、選択や更新の連続操作を防ぐ。
    def set_busy(value):
        nonlocal busy
        busy = value
        progress.visible = value
        status_row.visible = value or bool(message.value)
        refresh.disabled = value
        menu.disabled = value
        map_stack.disabled = value
        region_rows.disabled = value

    # 地図・地方別一覧・県のカードから、選択された地域コードを受け取る。
    async def select_area(event):
        nonlocal selected_code
        if busy:
            return
        selected_code = event.control.data
        message.value = ""
        # 取得済みの地域は保存した予報を使い、未取得の場合にだけ通信する。
        if selected_code not in forecasts:
            set_busy(True)
            message.value = "天気情報を取得しています"
            page.update()
            try:
                forecasts[selected_code] = await fetch_forecast(selected_code)
                message.value = ""
            except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
                message.value = "天気情報の取得に失敗しました。最新にするボタンで再試行してください。"
            finally:
                set_busy(False)
        status_row.visible = bool(message.value)
        show_selected()
        render_overview()
        page.update()

    # 「最新にする」で全国の代表地域と選択地域の予報を再取得する。
    async def refresh_weather(event=None):
        nonlocal map_date
        if busy:
            return
        if not area_data:
            await load_areas()
            return
        set_busy(True)
        # 日付をまたいで更新した場合も、翌日の予報を選び直す。
        map_date = datetime.now(JST).date() + timedelta(days=1)
        map_caption.value = f"{map_date:%m月%d日} の予報 · 地点をクリックして詳細へ"
        list_caption.value = f"{map_date:%m/%d} の最高気温"
        message.value = "全国の天気情報を取得しています"
        forecasts.clear()
        render_overview()
        page.update()
        codes = [region["code"] for region in representatives]
        if selected_code and selected_code not in codes:
            codes.append(selected_code)
        semaphore = asyncio.Semaphore(4)

        # 1地域分の予報を取得し、取得の成功・失敗を返す。
        async def fetch_one(code):
            # 同時に行う通信を4件に制限する。
            async with semaphore:
                try:
                    forecasts[code] = await fetch_forecast(code)
                    return True
                except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
                    return False

        try:
            # 各地域の通信が終わるまで待ち、取得できなかった地域数を表示する。
            results = await asyncio.gather(*(fetch_one(code) for code in codes))
            failed = results.count(False)
            message.value = f"{failed}地域の取得に失敗しました。最新にするボタンで再試行してください。" if failed else ""
            updated.value = f"{datetime.now(JST):%Y/%m/%d %H:%M} 取得 · 気象庁の天気予報"
            show_selected()
            render_overview()
        finally:
            set_busy(False)
            page.update()

    # 初回起動時に、地域一覧と予報区・気温地点の対応表を取得する。
    async def load_areas():
        nonlocal area_data, short_areas, week_areas, representatives, selected_code
        set_busy(True)
        page.update()
        try:
            area_data = await asyncio.to_thread(get_area_data)
            short_areas = await asyncio.to_thread(get_json, "forecast/const/forecast_area.json")
            week_areas = await asyncio.to_thread(get_json, "forecast/const/week_area.json")
            if not isinstance(short_areas, dict) or not isinstance(week_areas, dict):
                raise ValueError("地域対応表の形式が不正です")
            menu.content = create_area_list(area_data, select_area)
            representatives = get_representative_areas(area_data)
            if not representatives:
                raise ValueError("代表地域がありません")
            # 初期表示は、APIから取得した地方一覧の最初の代表地域にする。
            selected_code = representatives[0]["code"]
            message.value = ""
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            area_data = {}
            updated.value = "地域一覧を取得できませんでした"
            message.value = "地域一覧の取得に失敗しました。最新にするボタンで再試行してください。"
        finally:
            set_busy(False)
            page.update()
        if area_data:
            await refresh_weather()

    # 更新ボタンと、全国マップ・詳細・地方別一覧のパネルを作る。
    refresh = ft.Button(
        content="最新にする", on_click=refresh_weather,
        bgcolor="white", color="#244D69",
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=24)),
    )
    map_caption = ft.Text(f"{map_date:%m月%d日} の予報 · 地点をクリックして詳細へ",
                          size=13, color="#617E91")
    list_caption = ft.Text(f"{map_date:%m/%d} の最高気温", size=12, color="#617E91")
    map_surface = ft.Container(height=720, content=map_stack, on_size_change=resize_map)
    # 広い画面では地図が左、詳細が右になり、狭い画面では縦に並ぶ。
    map_panel = ft.Container(
        col={"xs": 12, "lg": 8}, bgcolor="white", border_radius=26, padding=22,
        border=ft.Border.all(1, "#DCEAF3"),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Text("全国の天気", size=21, color="#183D56", weight=ft.FontWeight.BOLD),
                map_caption, map_surface,
            ],
        ),
    )
    side_panel = ft.Column(
        col={"xs": 12, "lg": 4}, spacing=18,
        controls=[
            detail,
            ft.Container(
                bgcolor="white", border_radius=24, padding=20,
                border=ft.Border.all(1, "#DCEAF3"),
                content=ft.Column(controls=[
                    ft.Text("地方ごとの天気", size=18, color="#183D56", weight=ft.FontWeight.BOLD),
                    list_caption, region_rows,
                ], spacing=12),
            ),
        ],
    )
    render_overview()
    detail.content = ft.Text("全国の予報を取得しています", color="#617E91")
    # ヘッダー、地域選択、全国マップ、週間予報の順に画面へ追加する。
    page.add(ft.Container(
        expand=True, padding=24,
        content=ft.Column(
            expand=True, scroll=ft.ScrollMode.AUTO, spacing=20,
            controls=[
                ft.Row(
                    controls=[
                        ft.Column(expand=True, spacing=4, controls=[
                            ft.Text("日本の天気", size=34, weight=ft.FontWeight.BOLD, color="#183D56"),
                            updated,
                        ]),
                        refresh,
                    ],
                ),
                status_row,
                ft.Container(
                    bgcolor="#E2EEF7", border_radius=18,
                    content=ft.ExpansionTile(
                        title=ft.Text("すべての地域から選ぶ", color="#244D69", size=15),
                        controls=[menu], maintain_state=True,
                    ),
                ),
                ft.ResponsiveRow(controls=[map_panel, side_panel], spacing=20, run_spacing=20),
                region_title, details, cards,
            ],
        ),
    ))
    await load_areas()


# このファイルを直接実行したとき、assetsを画像の参照先にして起動する。
if __name__ == "__main__":
    ft.run(main, assets_dir=str(ASSETS_DIR))
