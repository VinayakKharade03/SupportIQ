import time

from app.services.understand import understand

CASES = [
    ("I want to see what's in my basket", "open_screen"),
    ("could you pull up my past purchases", "open_screen"),
    ("let me look at everything you sell", "open_screen"),
    ("take me to the previous page", "open_screen"),
    ("return to the main menu", "open_screen"),
    ("I want to check out some cheap earphones", "show_products"),
    ("got any premium laptops", "show_products"),
    ("headphones below 2000 please", "show_products"),
    ("open the fashion and footwear section", "show_products"),
    ("now look for the grocery menu", "show_products"),
    ("what running shoes do you have", "show_products"),
    ("a headphone might be helpful", "show_products"),
    ("I'm looking for a gift for a baby", "show_products"),
    ("add Boot Airbuds 141 Gen 2 to my cart", "add_to_cart"),
    ("I'll take two packets of basmati rice", "add_to_cart"),
    ("get rid of the headphones in my cart", "remove_from_cart"),
    ("I don't want the rice anymore", "remove_from_cart"),
    ("where has my parcel reached", "order_status"),
    ("has my last order shipped", "order_status"),
    ("please call off order 24", "cancel_order"),
    ("go ahead and place the order", "confirm_order"),
    ("how do I connect my earbuds to my phone", "support"),
    ("my earbuds won't charge", "support"),
    ("is the Jibel Go 4 waterproof", "support"),
    ("how long is the warranty", "support"),
    ("I want my money back", "support"),
    ("the left side has gone silent", "support"),
    ("thanks a lot for your help", "chat"),
    ("good evening", "chat"),
    ("what's the weather today", "unsure"),
]

correct, times = 0, []
for said, expected in CASES:
    start = time.time()
    r = understand(said)
    times.append(time.time() - start)
    ok = r["action"] == expected
    correct += ok
    details = {k: v for k, v in r.items() if k != "action" and v not in ("", 0, 1)}
    print(f"{'ok  ' if ok else 'MISS'} {times[-1]:.1f}s | {said} -> {r['action']} {details}")

print(f"\ncorrect: {correct}/{len(CASES)} | average {sum(times[1:]) / len(times[1:]):.2f}s | slowest {max(times[1:]):.2f}s")
