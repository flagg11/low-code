"""Проверка контрольного комплекта без внешних библиотек и сетевых запросов."""

import csv
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
FACTORS = ROOT / "03-factors"
LOCO = ROOT / "04-locomotives"
NN = ROOT / "06-neural"
WEATHER = ROOT / "07-weather"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def table(file):
    with file.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.reader(src, delimiter=";"))[1:]


def package(file):
    with ZipFile(file) as z:
        check(z.testzip() is None, file.name)
        root = ET.fromstring(z.read("Unit_0/Unit.xml"))
        for node in root.iter("Engine"):
            ref = node.get("FileName", "")
            if ref.endswith(".txt"):
                check((file.parent / ref).is_file(), f"Нет источника {ref}")
    return root


def workbook(path):
    """Читает сохранённые значения и результаты формул без их пересчёта."""
    with ZipFile(path) as z:
        check(z.testzip() is None, path.name)
        strings = ["".join(el.itertext()) for el in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        names = ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
        result = {}
        for i, el in enumerate(names, 1):
            sheet = ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))
            rows = []
            for row in sheet.findall(".//{*}sheetData/{*}row"):
                record = {}
                for cell in row.findall("{*}c"):
                    field = re.match("[A-Z]+", cell.get("r"))[0]
                    value = cell.findtext("{*}v")
                    kind = cell.get("t", "n")
                    check(kind != "e", f"Ошибка Excel в {path.name}, {el.get('name')}, {cell.get('r')}")
                    if kind == "s":
                        value = strings[int(value)]
                    elif kind == "inlineStr":
                        value = "".join(cell.itertext())
                    elif kind == "n" and value:
                        value = float(value)
                    record[field] = value
                rows.append(record)
            result[el.get("name")] = rows[1:]
        return result


def verify_sales():
    folder = ROOT / "01-sales"
    package(folder / "Sales.lgp")
    cust = {r[0]: float(r[4]) for r in table(folder / "Practicum_1.Customers(1).txt")}
    orders = table(folder / "Practicum_1.Sales(1).txt")
    book = workbook(folder / "Sales.xlsx")
    check(len(cust) == 8 and len(orders) == len(book["Заказы"]) == 15, "Количество заказов")
    for r, row in zip(orders, book["Заказы"]):
        quantity, price, rate = int(r[4]), float(r[5]), cust[r[1]]
        gross = quantity * price
        due = gross * (1 - rate / 100)
        expected_date = (date.fromisoformat(r[6]) - date(1899, 12, 30)).days
        check(row["A"] == int(r[0]) and row["B"] == r[1] and row["I"] == rate, "Слияние")
        for field, value in zip("JKLMNOP", (gross, due/quantity, due, gross-due,
                                           int(quantity >= 5), expected_date, int(r[6][:4]))):
            check(math.isclose(float(row[field]), value), f"Заказ {r[0]}, поле {field}")
    check(math.isclose(book["Итоги"][6]["B"], 319008.9), "Итог по продажам")
    print("01 · 15 заказов, 8 клиентов, все скидки совпали")


def verify_quality():
    folder = ROOT / "02-quality"
    for key, profiles, count in (("", 57, 61), ("100", 62, 62)):
        package(folder / f"Quality{key}.lgp")
        suffix = "_" + key if key else ""
        src = table(folder / f"Sales_Dirty{suffix}.txt")
        book = workbook(folder / f"Sales_Cleaned{suffix}.xlsx")
        rows = book["Очищенные данные"]
        details = book["Заказы"]
        check(len(src) == len(book["Аудит"]) == 100, "Аудит")
        check(len(rows) == len({r["A"] for r in rows}) == profiles, "Профили")
        check(len(details) == count and len({r["A"] for r in details}) == count, "Заказы")
        check(sum(1 <= int(r[4]) <= 9 for r in src) == 77, "Выбросы")
        check(all(r["E"] > 0 and r["I"] and r["J"] is not None for r in details), "Пропуски")
        for p in rows:
            orders = [r for r in details if r["B"] == p["A"]]
            check(p["C"] == p["B"].lower().replace(" ", ""), "Очистка имени")
            check(re.fullmatch(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", p["F"])
                  and p["K"] == "1", "Проверка почты")
            check(len(orders) == p["G"] and sum(r["E"] * r["F"] for r in orders) == p["J"],
                  "Суммы по клиенту")
        print(f"02 · {suffix or 'основной файл'} · профилей {profiles}, заказов после очистки {count}")


def verify_factors():
    for key, n, kept in (("50", 20, 10), ("300", 369, 13)):
        package(FACTORS / f"Factors_{key}.lgp")
        src = table(FACTORS / f"Dataset_RoalWay_{key}.txt")
        book = workbook(FACTORS / f"Analysis_{key}.xlsx")
        check(len(src) == n == len(book["Координаты"]), key)
        matrix = book["Матрица"]
        check(len(matrix) == 14 and len(book["Пары"]) == 196, "Размер матрицы")
        for i in range(14):
            for j in range(14):
                r = matrix[i][chr(66 + j)]
                check(abs(r) <= 1.000001 and math.isclose(r, matrix[j][chr(66 + i)], abs_tol=1e-10),
                      "Матрица корреляций несимметрична")
                if i == j:
                    check(math.isclose(r, 1), "Диагональ матрицы")
        selected = []
        for r in book["Нагрузки"]:
            v = [r[k] for k in "BCD"]
            groups = [i for i in range(3) if v[i] >= 0.7 and max(v[:i] + v[i+1:]) < 0.5]
            if groups:
                selected.append(r["A"])
        check(len(selected) == kept and set(selected) == {r["A"] for r in book["Отбор"]},
              "Отбор признаков")
        print(f"03 · {key} — {n} строк, отобрано {kept} признаков")


def verify_locomotives():
    model = package(LOCO / "Mileage.lgp")
    groups = defaultdict(set)
    for r in table(LOCO / "events.txt"):
        check(len(r) == 10, "Структура события")
        groups[r[0]].add(r[4])
    book = workbook(LOCO / "Locomotives.xlsx")
    rules = book["Правила"]
    check(len(rules) == 17 and len(groups) == 500, "Количество правил или случаев")
    for row in rules:
        a, b = [set(row[k].split(" + ")) for k in ("B", "C")]
        n, m, both = [sum(v <= g for g in groups.values()) for v in (a, b, a | b)]
        metrics = (n, m, both, both / 500, both / n, both * 500 / (n * m))
        check(all(math.isclose(row[k], val) for k, val in zip("DEFGHI", metrics)),
              f"Правило {row['A']}")
    cases = book["Пробег"]
    check(len(cases) == 499 and "T500" not in {r["A"] for r in cases}, "Случаи для регрессии")
    stats = model.find(".//RegressionStatistics")
    train_sse = float(stats.get("SumOfSquaredError"))
    test_rmse = math.sqrt((sum((r["I"]-r["J"])**2 for r in cases) - train_sse) / 100)
    check(math.isclose(test_rmse, book["Статистика"][-1]["B"]), "Тестовый RMSE")
    print(f"04 · {len(rules)} правил, {len(cases)} полных случаев, RMSE на тесте {test_rmse:.2f} км")


def verify_forecasts():
    folder = ROOT / "05-forecast"
    root = package(folder / "Forecast.lgp")
    data = table(folder / "Dataset_Arimax.txt")
    book = workbook(folder / "Forecast.xlsx")
    trees = list(root.iter("TrainingTree"))
    check(len(trees) == 3 and len(data) == 120, "Модели и месяцы")
    check(len(book["Прогноз"]) == 12 and len(book["История"]) == 120, "Длина рядов")
    for i, t in enumerate(trees, 1):
        result = t.find(f"Node[@Index='{t.get('FinalModel')}']/TrainingResults")
        model = result.find("ARIMAXModel")
        check(model.get("ExtCount") == ("10" if i == 3 else "0"), "Внешние факторы")
        check(model.get("IncludeSeasonality") == ("false" if i == 1 else "true"), "Сезонность")
        if i > 1:
            check([model.get(k) for k in ("PS","DS","QS","SeasonalPeriod")] ==
                  ["1","1","1","12"], "Сезонные порядки")
        details = workbook(folder / f"Метрики ARIMAX задача {i}.xlsx")
        metrics = {r["A"]: r["C"] for r in details[f"Задача_{i}"]}
        check(len(metrics) == 13 and len(details["Ряд"]) == 132, "Ряд и сводка")
        for field, column in zip(("RMSError","AvgRelError","AIC","R2"), "BCDE"):
            val = float(result.find("TrainStatistics").get(field))
            key = "Train" + field if field.endswith("Error") else field
            check(math.isclose(val, metrics[key]) and math.isclose(val, book["Сравнение"][i-1][column]), key)
        for j, r in enumerate(details["Ряд"]):
            month = date(2015 + j // 12, 1 + j % 12, 1)
            check(r["A"] == (month - date(1899, 12, 30)).days, "Дата ряда")
            if j < 120:
                check(month.isoformat() == data[j][0] and math.isclose(r["B"], float(data[j][1])/1e6), "Факт")
            else:
                monthly = book["Прогноз"][j-120]
                check(r["D"] <= r["C"] <= r["E"] and monthly["A"] == r["A"] and
                      math.isclose(r["C"], monthly["BCD"[i-1]]), "Прогноз")
                if j < 123:
                    check(math.isclose(r["C"], book["Сравнение"][i-1]["FGH"[j-120]]), "Первый квартал")
        svg = ET.parse(folder / f"Прогноз_Задача_{i}.svg")
        check(len(svg.findall(".//{*}path")) > 120, "График")
    print("05 · три модели, 120 месяцев истории и 12 месяцев прогноза")


def verify_models():
    nets = []
    for name in ("Clients", "Predict"):
        t = package(NN / (name + ".lgp"))
        nets.append([ET.tostring(node).strip() for node in t.iter("NeuralNetModel")])
    check(len(nets[0]) == 2 and nets[0] == nets[1], "Проверьте версии обученных моделей")
    book = workbook(NN / "Result.xlsx")
    source = table(NN / "Clients_for_NN_clastering_25_2.txt")
    rows = book["Прогнозы"]
    check(len(rows) == len(source) == 25 and all(len(r) == 8 for r in rows), "Размер прогноза")
    check({r["B"] for r in rows} == {r[1] for r in source} and len({r["B"] for r in rows}) == 25,
          "Соединение по ИНН")
    check(Counter(r["C"] for r in book["Кластеры"]) == {0: 292, 1: 167, 2: 52}, "Кластеры")
    mape = sum(abs(r["E"] / r["F"] - 1) for r in rows) / len(rows)
    check(math.isclose(mape, sum(r["E"] for r in book["Отклонения"]) / 25), "Прогноз платы")
    print(f"06 · {len(rows)} клиентов, средняя абсолютная процентная ошибка {mape:.2%}")


def verify_weather():
    wf = json.loads((WEATHER / "moscow-weather.json").read_text(encoding="utf8"))
    nodes = {node["type"].split(".")[-1]: node for node in wf["nodes"]}
    check(wf["settings"]["timezone"] == "Europe/Moscow", "Часовой пояс")
    check(not wf["active"] and all(nodes[k].get("disabled") for k in
          ("scheduleTrigger", "readWriteFile", "emailSend")), "Настройки первого запуска")
    check(nodes["scheduleTrigger"]["parameters"]["rule"]["interval"][0]["minutesInterval"] == 5,
          "Период запуска")
    check(nodes["convertToFile"]["parameters"]["binaryPropertyName"] ==
          nodes["emailSend"]["parameters"]["options"]["attachments"] == "data", "Поле вложения")
    rows = workbook(WEATHER / "moscow_forecast_2026-12-18.xlsx")["Москва"]
    check(len(rows) == 30, "Длина прогноза погоды")
    for i, r in enumerate(rows):
        check(date.fromisoformat(r["A"]) == date(2026, 12, 18) + timedelta(days=i)
              and r["B"] and r["C"] >= r["D"], f"Прогноз погоды за {r['A']}")
    print(f"07 · {len(rows)} дней, с {rows[0]['A']} по {rows[-1]['A']}")


if __name__ == "__main__":
    verify_sales()
    verify_quality()
    verify_factors()
    verify_locomotives()
    verify_forecasts()
    verify_models()
    verify_weather()
    print("Контрольный комплект проверен.")

