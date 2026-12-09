# 三角関数・指数関数・対数関数に使う標準ライブラリ。
import math
from dataclasses import field

import flet as ft

@ft.control
class CalcButton(ft.Button):
    expand: int = field(default_factory=lambda: 1)

@ft.control
class DigitButton(CalcButton):
    bgcolor: ft.Colors = ft.Colors.WHITE_24
    color: ft.Colors = ft.Colors.WHITE

@ft.control
class ActionButton(CalcButton):
    bgcolor: ft.Colors = ft.Colors.ORANGE
    color: ft.Colors = ft.Colors.WHITE

@ft.control
class ExtraActionButton(CalcButton):
    bgcolor: ft.Colors = ft.Colors.BLUE_GREY_100
    color: ft.Colors = ft.Colors.BLACK

@ft.control
class CalculatorApp(ft.Container):
    def init(self):
        self.reset()
        self.width = 350
        self.bgcolor = ft.Colors.BLACK
        self.border_radius = ft.BorderRadius.all(20)
        self.padding = 20
        self.result = ft.Text(value="0", color=ft.Colors.WHITE, size=20)

        # 科学計算キーは初期状態で隠し、角度単位は度（DEG）と表示する。
        self.science_buttons = ft.Column(
            visible=False,
            controls=[
                ft.Text("角度単位：度 (DEG)", color=ft.Colors.WHITE),
                # 1行目に三角関数のボタンを並べる。
                ft.Row(
                    controls=[
                        ExtraActionButton(content=name, on_click=self.button_clicked)
                        for name in ("sin", "cos", "tan")
                    ]
                ),
                # 2行目に指数関数と2種類の対数関数を並べる。
                ft.Row(
                    controls=[
                        ExtraActionButton(content=name, on_click=self.button_clicked)
                        for name in ("exp", "log", "ln")
                    ]
                ),
            ],
        )

        self.content = ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        ExtraActionButton(
                            # このボタンで科学計算キーの表示を切り替える。
                            content="科学計算モード", on_click=self.button_clicked
                        ),
                    ]
                ),
                ft.Row(
                    controls=[self.result],
                    alignment=ft.MainAxisAlignment.END,
                ),
                self.science_buttons,
                ft.Row(
                    controls=[
                        ExtraActionButton(content="AC", on_click=self.button_clicked),
                        ExtraActionButton(content="+/-", on_click=self.button_clicked),
                        ExtraActionButton(content="%", on_click=self.button_clicked),
                        ActionButton(content="/", on_click=self.button_clicked),
                    ]
                ),
                ft.Row(
                    controls=[
                        DigitButton(content="7", on_click=self.button_clicked),
                        DigitButton(content="8", on_click=self.button_clicked),
                        DigitButton(content="9", on_click=self.button_clicked),
                        ActionButton(content="*", on_click=self.button_clicked),
                    ]
                ),
                ft.Row(
                    controls=[
                        DigitButton(content="4", on_click=self.button_clicked),
                        DigitButton(content="5", on_click=self.button_clicked),
                        DigitButton(content="6", on_click=self.button_clicked),
                        ActionButton(content="-", on_click=self.button_clicked),
                    ]
                ),
                ft.Row(
                    controls=[
                        DigitButton(content="1", on_click=self.button_clicked),
                        DigitButton(content="2", on_click=self.button_clicked),
                        DigitButton(content="3", on_click=self.button_clicked),
                        ActionButton(content="+", on_click=self.button_clicked),
                    ]
                ),
                ft.Row(
                    controls=[
                        DigitButton(
                            content="0", expand=2, on_click=self.button_clicked
                        ),
                        DigitButton(content=".", on_click=self.button_clicked),
                        ActionButton(content="=", on_click=self.button_clicked),
                    ]
                ),
            ]
        )

    def format_number(self, num):
        if num % 1 == 0:
            return int(num)
        else:
            return num


    def button_clicked(self, e):
        data = e.control.content
        print(f"Button clicked with data = {data}")
        # モードを切り替えても、表示値と途中の計算は保持する。
        if data in ("科学計算モード", "標準モード"):
            # not で表示・非表示を反転し、戻るモード名をボタンに表示する。
            self.science_buttons.visible = not self.science_buttons.visible
            if self.science_buttons.visible:
                e.control.content = "標準モード"
            else:
                e.control.content = "科学計算モード"

        elif self.result.value == "Error" or data == "AC":
            self.result.value = "0"
            self.reset()

        elif data in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "."):
            if self.result.value == "0" or self.new_operand:
                self.result.value = data
                self.new_operand = False
            else:
                self.result.value = self.result.value + data

        # 表示値だけを変換し、保留中の四則演算には結果を渡す。
        elif data in ("sin", "cos", "tan", "exp", "log", "ln"):
            self.result.value = self.scientific_calculate(self.result.value, data)
            # 次に数字を押したときは、結果に追記せず新しい数値を入力する。
            self.new_operand = True

        elif data in ("+", "-", "*", "/"):
            self.result.value = self.calculate(
                self.operand1, float(self.result.value), self.operator
            )
            self.operator = data
            if self.result.value == "Error":
                self.operand1 = "0"
            else:
                self.operand1 = float(self.result.value)
            self.new_operand = True

        elif data in ("="):
            self.result.value = self.calculate(
                self.operand1, float(self.result.value), self.operator
            )
            self.reset()

        elif data in ("%"):
            self.result.value = float(self.result.value) / 100
            self.reset()

        elif data in ("+/-"):
            if float(self.result.value) > 0:
                self.result.value = "-" + str(self.result.value)

            elif float(self.result.value) < 0:
                self.result.value = str(
                    self.format_number(abs(float(self.result.value)))
                )

        self.update()

    def format_number(self, num):
        if num % 1 == 0:
            return int(num)
        else:
            return num

    # 表示値と押された関数名を受け取り、結果または Error を返す。
    def scientific_calculate(self, value, function):
        try:
            # 画面の文字列を、小数を扱える数値に変換する。
            number = float(value)
            if function in ("sin", "cos", "tan"):
                # 角度を一周以内に収めてからラジアンに変換する。
                degrees = math.remainder(number, 360)
                radians = math.radians(degrees)

                if function == "sin":
                    result = math.sin(radians)
                    # 本来0になる角度では、計算誤差を取り除く。
                    if abs(degrees) == 180:
                        result = 0
                elif function == "cos":
                    result = math.cos(radians)
                    # cos(±90°) は正確に0として表示する。
                    if abs(degrees) == 90:
                        result = 0
                elif function == "tan":
                    # tan は90°の奇数倍で定義されないためエラーにする。
                    if abs(degrees) == 90:
                        return "Error"
                    result = math.tan(radians)
                    # 本来0になる角度では、計算誤差を取り除く。
                    if abs(degrees) == 180:
                        result = 0

                # 変換や三角関数で生じる末尾の丸め誤差を抑える。
                result = float(f"{result:.15g}")
            elif function == "exp":
                # 自然対数の底 e を number 乗する。
                result = math.exp(number)
            elif function == "log":
                # 底が10の常用対数を求める。0以下は例外になる。
                result = math.log10(number)
            elif function == "ln":
                # 底が e の自然対数を求める。0以下は例外になる。
                result = math.log(number)
            else:
                return "Error"

            # 既存の処理で整数の不要な小数部を除き、表示用の文字列にする。
            return str(self.format_number(result))
        except (ValueError, OverflowError):
            # 定義域外の入力や指数のオーバーフローを画面に表示する。
            return "Error"

    def calculate(self, operand1, operand2, operator):
        if operator == "+":
            return self.format_number(operand1 + operand2)

        elif operator == "-":
            return self.format_number(operand1 - operand2)

        elif operator == "*":
            return self.format_number(operand1 * operand2)

        elif operator == "/":
            if operand2 == 0:
                return "Error"
            else:
                return self.format_number(operand1 / operand2)

    def reset(self):
        self.operator = "+"
        self.operand1 = 0
        self.new_operand = True

def main(page: ft.Page):
    page.title = "Appleの電卓のパクリ"
    # create application instance
    calc = CalculatorApp()

    # add application's root control to the page
    page.add(calc)

if __name__ == "__main__":
    ft.run(main)
