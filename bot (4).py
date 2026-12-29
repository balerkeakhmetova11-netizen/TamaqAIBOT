"""MK Family WhatsApp bot (прототип). Без библиотек.
Тест в консоли:  python bot.py chat
Сервер WhatsApp: python bot.py   (нужны переменные WA_TOKEN, PHONE_ID, VERIFY_TOKEN)
"""
import json, os, re, sys, threading, urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
MENU = json.load(open(os.path.join(HERE, "menu.json"), encoding="utf-8"))
TZ = timezone(timedelta(hours=5))          # Казахстан
USERS, SEEN = {}, set()

def norm(t):
    return t.lower().translate(str.maketrans("әғқңөұүіһё", "агкноууихе"))

def has(t, *words):                        # начало слова
    return any(re.search(r"\b" + w, t) for w in words)

NUMS = {"один":1,"одного":1,"бир":1,"двое":2,"двоих":2,"два":2,"еки":2,"екеу":2,
        "трое":3,"троих":3,"три":3,"уш":3,"четверо":4,"четыре":4,"торт":4,"пять":5,"бес":5}
CUISINES = {"азиат":["азиат","суши","ролл","лапш","вок"], "восточная":["восточ","плов","шыгыс"],
            "турецкая":["турец","донер","турик"], "европейская":["европ","паст","пицц"]}

def understand(text, s):
    t = norm(text)
    m = re.search(r"(\d[\d ]{2,})\s*(?:₸|тг|тенге)?", t) or re.search(r"(\d+)\s*(?:тыс|мын)", t)
    if m:
        v = int(m.group(1).replace(" ", "")); s["budget"] = v * 1000 if v < 100 else v
    p = re.search(r"\b(\d{1,2})\s*(?:чел|адам|персон)", t) or re.search(r"(?:нас|на)\s+(\d{1,2})\b(?!\s*\d)", t)
    if p: s["people"] = int(p.group(1))
    for w, n in NUMS.items():
        if re.search(rf"\b{w}(?:еу|уге|умиз|га|ге)?\b", t): s["people"] = n
    for c, keys in CUISINES.items():
        if has(t, *keys): s["cuisine"] = c
    if has(t, "без остр", "не остр", "неостр", "ащы емес", "ащысыз"): s["spicy"] = False
    elif has(t, "остр", "ащы"): s["spicy"] = True
    if has(t, "без молоч", "без лактоз", "сутсиз"): s["no_dairy"] = True
    if has(t, "детск", "ребен", "балага", "балалар"): s["kids"] = True

def allowed(i, s):
    if s.get("spicy") is False and i.get("spicy", True): return False   # нет данных = не предлагаем
    if s.get("no_dairy") and i.get("dairy", True): return False
    return True

def is_open(r, when):
    a, b, now = r["open"], r["close"], when.strftime("%H:%M")
    return a <= now < b if a < b else (now >= a or now < b)

def make_set(r, s):
    n, left, cart = s["people"], s["budget"], []
    mains = sorted([i for i in r["items"] if i["category"] == "main" and allowed(i, s)
                    and (not s.get("kids") or i.get("kids"))] or
                   [i for i in r["items"] if i["category"] == "main" and allowed(i, s)],
                   key=lambda i: -i["price"])
    for k in range(n):                      # по блюду на человека, не выходя за бюджет
        if not mains: return None
        cheapest = min(i["price"] for i in mains)
        fit = [i for i in mains if i["price"] <= left - cheapest * (n - k - 1)]
        if not fit: return None
        pick = next((i for i in fit if i not in cart), fit[0])
        cart.append(pick); left -= pick["price"]
    return cart

def total(c): return sum(i["price"] for i in c)
def show(c): return "\n".join(f"• {i['name']} — {i['price']} ₸" for i in c) + f"\nИтого: {total(c)} ₸"

def recommend(s):
    now = datetime.now(TZ) + timedelta(minutes=30)
    found = []
    for r in MENU:
        if s.get("cuisine") and r["cuisine"] != s["cuisine"]: continue
        if not is_open(r, datetime.now(TZ)) or not is_open(r, now): continue
        cart = make_set(r, s)
        if cart: found.append((r, cart))
    if not found:
        return "Сейчас под эти условия ничего нет. Напишите другую кухню или бюджет."
    s["options"], s["step"] = found[:2], "choose"
    out = [f"{n}) {r['name']}: кухня {r['cuisine']}, открыт до {r['close']}, в бюджете\n{show(c)}"
           for n, (r, c) in enumerate(found[:2], 1)]
    return "\n\n".join(out) + "\n\nНапишите номер варианта."

def reply(user, text):
    s = USERS.setdefault(user, {})
    t = norm(text).strip()
    if has(t, "заново", "отмена", "/start", "басынан"):
        USERS[user] = {}; return "Начинаем заново. Что хотите заказать?"
    step = s.get("step")
    yes = has(t, "да", "иа", "ия", "давай", "ок", "хорошо", "жарайды")
    no = has(t, "нет", "жок", "не надо", "керек емес")
    if step == "choose" and t[:1] in ("1", "2") and int(t[0]) <= len(s["options"]):
        r, cart = s["options"][int(t[0]) - 1]
        s.update(rest=r, cart=list(cart))
        extra = [i for i in r["items"] if i["category"] in ("drink", "dessert", "salad") and allowed(i, s)]
        if extra:                           # одна допродажа из того же ресторана
            u = min(extra, key=lambda i: (i["category"] != "drink", i["price"]))
            s.update(upsell=u, step="upsell")
            over = total(cart) + u["price"] - s["budget"]
            note = f" Это на {over} ₸ больше бюджета." if over > 0 else ""
            return f"Добавить {u['name']} за {u['price']} ₸?{note} (да/нет)"
        s["step"] = "type"; return "Самовывоз или доставка?"
    if step == "upsell" and (yes or no):
        if yes and not no: s["cart"].append(s["upsell"])
        s["step"] = "type"; return "Самовывоз или доставка?"
    if step == "type":
        if has(t, "достав", "жеткиз"): s.update(type="доставка", step="address"); return "Напишите адрес."
        if has(t, "самовыв", "озим"): s.update(type="самовывоз", step="time"); return "На какое время? (например 19:30)"
        return "Напишите: самовывоз или доставка."
    if step == "address":
        s.update(address=text, step="time"); return "На какое время? (например 19:30)"
    if step == "time":
        m = re.search(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", t)
        if not m: return "Напишите время в формате 19:30."
        now = datetime.now(TZ)
        when = now.replace(hour=int(m[1]), minute=int(m[2]))
        if when < now + timedelta(minutes=30) or not is_open(s["rest"], when):
            return f"К этому времени не успеем. Нужно минимум 30 минут, часы: {s['rest']['open']}–{s['rest']['close']}."
        s.update(time=m[0], step="pay"); return "Оплата: наличные, карта или Kaspi?"
    if step == "pay":
        s.update(pay=text, step="confirm")
        return (f"Проверьте заказ ({s['rest']['name']}):\n{show(s['cart'])}\n{s['type']} {s.get('address','')}\n"
                f"Время: {s['time']}, оплата: {s['pay']}\nПодтверждаете? (да/нет)")
    if step == "confirm" and (yes or no):
        if no: USERS[user] = {}; return "Заказ отменён."
        order = {k: s.get(k) for k in ("cart", "type", "address", "time", "pay")}
        order.update(guest=user, restaurant=s["rest"]["name"])
        with open(os.path.join(HERE, "orders.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(order, ensure_ascii=False) + "\n")
        if os.getenv("OPERATOR"):
            send(os.environ["OPERATOR"], "Новый заказ:\n" + json.dumps(order, ensure_ascii=False))
        USERS[user] = {}; return "Готово! Заказ передан оператору."
    understand(text, s)
    if not s.get("people"): s["step"] = "people"; 
    if s.get("step") == "people" and t.isdigit(): s["people"] = int(t)
    if not s.get("people"): return "Сәлем! На сколько человек? / Неше адамга?"
    if not s.get("budget"):
        if t.isdigit() and int(t) >= 500: s["budget"] = int(t)
        else: s["step"] = "budget"; return "Какой бюджет в тенге?"
    if "spicy" not in s:
        if s.get("step") == "spicy": s["spicy"] = not (no or has(t, "не "))
        else: s["step"] = "spicy"; return "Острое можно? (да/нет)"
    return recommend(s)

def send(to, text, retry=True):
    req = urllib.request.Request(
        f"https://graph.facebook.com/{os.getenv('API_VERSION', 'v23.0')}/{os.environ['PHONE_ID']}/messages",
        data=json.dumps({"messaging_product": "whatsapp", "to": to, "type": "text",
                         "text": {"body": text}}).encode(),
        headers={"Authorization": "Bearer " + os.environ["WA_TOKEN"], "Content-Type": "application/json"})
    try: urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        err = e.read().decode() if hasattr(e, "read") else str(e)
        # казахстанский номер в тестовом списке Meta может быть записан как 78...
        if retry and "131030" in err and to.startswith("77"):
            return send("78" + to[1:], text, False)
        print("Ошибка отправки:", err, flush=True)

def handle(data):
    for e in data.get("entry", []):
        for ch in e.get("changes", []):
            for m in ch.get("value", {}).get("messages", []):
                if m.get("type") != "text" or m["id"] in SEEN: continue
                SEEN.add(m["id"])
                send(m["from"], reply(m["from"], m["text"]["body"]))

class Hook(BaseHTTPRequestHandler):
    def do_GET(self):                       # проверка webhook от Meta
        q = parse_qs(urlparse(self.path).query)
        ok = q.get("hub.verify_token", [""])[0] == os.environ["VERIFY_TOKEN"]
        self.send_response(200 if ok else 403); self.end_headers()
        if ok: self.wfile.write(q.get("hub.challenge", [""])[0].encode())
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(200); self.end_headers()
        threading.Thread(target=handle, args=(json.loads(body),)).start()

if __name__ == "__main__":
    if "chat" in sys.argv:
        while True: print("Бот:", reply("test", input("Вы: ")))
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", 8000))), Hook).serve_forever()
