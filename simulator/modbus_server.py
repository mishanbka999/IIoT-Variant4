
import asyncio
import json
import os
import random
from datetime import datetime
from pathlib import Path

from pymodbus.server import StartAsyncTcpServer
from pymodbus.datastore import (
    ModbusSlaveContext,
    ModbusServerContext,
    ModbusSequentialDataBlock,
)

HOST = "127.0.0.1"
PORT = 5020
UPDATE_INTERVAL = 3
RESET_REGISTER = 14

DATA_FILE = Path(__file__).resolve().parent / "parts_counter.json"

# Educational simulation assumptions
IDEAL_CYCLE_TIME = 3
DEFECT_PROBABILITY = 0.03

MAX_COUNTER = 0xFFFFFFFF

STATUS_CODES = {
    "RUN": 1,
    "IDLE": 2,
    "FAULT": 3,
}


def validate_counter(value, name):
    if type(value) is not int or not 0 <= value <= MAX_COUNTER:
        raise ValueError(f"Invalid counter: {name}")
    return value


def load_state():
    state = {
        "parts_count": 0,
        "oee_parts_count": 0,
        "defective_count": 0,
        "run_time": 0,
        "planned_time": 0,
    }

    if not DATA_FILE.exists():
        print("Counter file not found. Starting from zero.")
        return state

    with open(DATA_FILE, "r", encoding="utf-8") as file:
        saved = json.load(file)

    # Legacy file compatibility.
    # Existing parts are not included in the new OEE period.
    for key in state:
        if key in saved:
            state[key] = validate_counter(saved[key], key)

    if state["defective_count"] > state["oee_parts_count"]:
        raise ValueError("Defective count exceeds OEE parts count")

    if state["run_time"] > state["planned_time"]:
        raise ValueError("Run time exceeds planned time")

    print(f"Restored parts counter: {state['parts_count']}")
    print(f"OEE parts: {state['oee_parts_count']}")
    print(f"Defective parts: {state['defective_count']}")
    print(f"Run time: {state['run_time']} s")
    print(f"Planned time: {state['planned_time']} s")

    return state


def save_state(state):
    temporary_file = DATA_FILE.with_suffix(".tmp")

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            {
                **state,
                "updated_at": datetime.now().isoformat(),
            },
            file,
            indent=4,
        )
        file.flush()
        os.fsync(file.fileno())

    os.replace(temporary_file, DATA_FILE)


def split_counter(value):
    return value & 0xFFFF, (value >> 16) & 0xFFFF


async def main():
    device = ModbusSlaveContext(
        hr=ModbusSequentialDataBlock(1, [0] * 100)
    )

    context = ModbusServerContext(
        slaves=device,
        single=True,
    )

    state = load_state()
    emergency_stop = False

    async def update_values():
        nonlocal emergency_stop
        while True:
            if emergency_stop:
                status = "FAULT"
            else:
                status = random.choices(
                    ["RUN", "IDLE", "FAULT"],
                    weights=[85, 10, 5],
                )[0]

            increment = 0
            defective_increment = 0

            if status == "RUN":
                vibration = random.uniform(1.0, 4.0)
                temperature = random.uniform(40.0, 65.0)
                current = random.uniform(5.0, 10.0)

                increment = random.randint(0, 1)

                defective_increment = sum(
                    random.random() < DEFECT_PROBABILITY
                    for _ in range(increment)
                )

            elif status == "IDLE":
                vibration = random.uniform(0.0, 0.5)
                temperature = random.uniform(30.0, 45.0)
                current = random.uniform(0.5, 2.0)

            else:
                vibration = random.uniform(6.0, 10.0)
                temperature = random.uniform(70.0, 95.0)
                current = random.uniform(10.0, 15.0)

            reset_request = device.getValues(3, RESET_REGISTER, count=1)[0]
            if reset_request == 1:
                if vibration < 7.0:
                    emergency_stop = False
                    print("Emergency stop reset accepted.", flush=True)
                else:
                    print("Reset rejected: vibration is too high.", flush=True)
                device.setValues(3, RESET_REGISTER, [0])

            next_state = state.copy()
            if vibration > 7.0:
                emergency_stop = True
                status = "FAULT"

            next_state["parts_count"] += increment
            next_state["oee_parts_count"] += increment
            next_state["defective_count"] += defective_increment

            # Every simulation tick represents 3 seconds.
            next_state["planned_time"] += UPDATE_INTERVAL

            if status == "RUN":
                next_state["run_time"] += UPDATE_INTERVAL

            for key, value in next_state.items():
                validate_counter(value, key)

            # Persist before exposing new register values.
            save_state(next_state)
            state.update(next_state)

            parts_low, parts_high = split_counter(
                state["parts_count"]
            )
            defects_low, defects_high = split_counter(
                state["defective_count"]
            )
            run_low, run_high = split_counter(
                state["run_time"]
            )
            planned_low, planned_high = split_counter(
                state["planned_time"]
            )
            oee_parts_low, oee_parts_high = split_counter(
                state["oee_parts_count"]
            )

            values = [
                round(vibration * 100),       # 0
                round(temperature * 100),     # 1
                round(current * 100),         # 2
                parts_low,                    # 3
                STATUS_CODES[status],         # 4
                parts_high,                   # 5
                defects_low,                  # 6
                defects_high,                 # 7
                run_low,                      # 8
                run_high,                     # 9
                planned_low,                  # 10
                planned_high,                 # 11
                oee_parts_low,                # 12
                oee_parts_high,               # 13
            ]

            device.setValues(3, 0, values)

            print(
                f"[{datetime.now():%H:%M:%S}] "
                f"Status={status} | "
                f"Vibration={vibration:.2f} mm/s | "
                f"Temperature={temperature:.2f} C | "
                f"Current={current:.2f} A | "
                f"Parts={state['parts_count']} | "
                f"OEE Parts={state['oee_parts_count']} | "
                f"Defects={state['defective_count']} | "
                f"Run={state['run_time']}s | "
                f"Planned={state['planned_time']}s",
                flush=True,
            )

            await asyncio.sleep(UPDATE_INTERVAL)

    print(f"Modbus TCP server: {HOST}:{PORT}", flush=True)

    updater = asyncio.create_task(update_values())

    try:
        await StartAsyncTcpServer(
            context=context,
            address=(HOST, PORT),
        )
    finally:
        updater.cancel()
        await asyncio.gather(
            updater,
            return_exceptions=True,
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nModbus server stopped.")
