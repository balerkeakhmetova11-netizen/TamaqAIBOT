import json
from xml.sax.saxutils import escape
from flask import Flask, request

app = Flask(__name__)
users = {}  # номер -> состояние диалога


def load_menu():
    with open("menu.json", encoding="utf-8") as f:
        return json.load(f)


def numbered(items):
    return "\n".join(f"{i}. {x}" for i, x in enumerate(items, 1))


def pick(text, items):
    if text.isdecimal() and 1 <= int(text) <= len(items):
        return items[int(text) - 1]
    return None


def answer(phone, text):
    menu = load_menu()
    places = list(menu)
    s = users.get(phone)
    if s is None or text == "0":
        users[phone] = {"step": "place"}
        return "Здравствуйте! Выберите ресторан:\n" + numbered(places)

    if s["step"] == "place":
        place = pick(text, places)
        if not place:
            return "Напишите номер:\n" + numbered(places)
        s.update(place=place, step="people")
        return "Сколько вас человек? Напишите число."

    if s["step"] == "people":
        if not (text.isdecimal() and 1 <= int(text) <= 50):
            return "Напишите число от 1 до 50."
        s.update(people=int(text), step="pp")
        return "Вы на ПП?\n1. Да\n2. Нет"

    if s["step"] == "pp":
        if text not in ("1", "2"):
            return "1. Да\n2. Нет"
        dishes = [d for d in menu[s["place"]]
                  if d["available"] and (text == "2" or d["pp"])]
        if not dishes:
            users.pop(phone)
            return "Сейчас подходящих блюд нет. Напишите 0, чтобы начать заново."
        s.update(dishes=[d["name"] for d in dishes], step="dish")
        lines = [f'{d["name"]} - {d["price"]} тг' for d in dishes]
        return "Сейчас в наличии:\n" + numbered(lines) + "\n\nНапишите номер. 0 - сначала."

    name = pick(text, s["dishes"])
    if not name:
        return "Напишите номер блюда или 0, чтобы начать заново."
    dish = next((d for d in menu[s["place"]] if d["name"] == name and d["available"]), None)
    if not dish:
        users.pop(phone)
        return "Это блюдо только что закончилось. Напишите 0."
    total = dish["price"] * s["people"]
    print(f'ЗАКАЗ {phone}: {s["place"]}, {name} x {s["people"]} = {total} тг', flush=True)
    users.pop(phone)
    return f'Заказ принят: {name} x {s["people"]} = {total} тг. Оператор скоро свяжется с вами.'


@app.post("/whatsapp")
def whatsapp():
    reply = answer(request.form.get("From", ""), request.form.get("Body", "").strip())
    xml = f"<Response><Message>{escape(reply)}</Message></Response>"
    return xml, 200, {"Content-Type": "application/xml"}


@app.get("/")
def home():
    return "Bot is running"
