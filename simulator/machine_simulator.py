
import random
import time
from datetime import datetime

# Симулятор промислового верстата (варіант №4)

parts_count = 0

while True:
    status = random.choices(
        ["RUN", "IDLE", "FAULT"],
        weights=[85, 10, 5]
    )[0]

    if status == "RUN":
        vibration = round(random.uniform(1.0, 4.0), 2)
        temperature = round(random.uniform(40.0, 65.0), 2)
        current = round(random.uniform(5.0, 10.0), 2)
        parts_count += random.randint(0, 2)

    elif status == "IDLE":
        vibration = round(random.uniform(0.0, 0.5), 2)
        temperature = round(random.uniform(30.0, 45.0), 2)
        current = round(random.uniform(0.5, 2.0), 2)

    else:
        vibration = round(random.uniform(6.0, 10.0), 2)
        temperature = round(random.uniform(70.0, 95.0), 2)
        current = round(random.uniform(10.0, 15.0), 2)

    print("\n------------------------------")
    print("Час:", datetime.now().strftime("%H:%M:%S"))
    print("Стан верстата:", status)
    print("Вібрація:", vibration, "мм/с")
    print("Температура:", temperature, "°C")
    print("Струм двигуна:", current, "A")
    print("Виготовлено деталей:", parts_count)

    time.sleep(3)
