
import json
import os
import queue
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from pymodbus.client import ModbusTcpClient
import paho.mqtt.client as mqtt


# ==========================================
# CONFIGURATION
# ==========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_DIR / ".env")

MODBUS_HOST = "127.0.0.1"
MODBUS_PORT = 5020

MQTT_HOST = "127.0.0.1"
MQTT_PORT = 8883
MQTT_TOPIC = "iiot/machine/telemetry"

MQTT_USERNAME = os.getenv("MQTT_USERNAME")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")
MQTT_CA_CERT = PROJECT_DIR / "mosquitto" / "certs" / "ca.crt"

IDEAL_CYCLE_TIME = 3
UPDATE_INTERVAL = 3
RECONNECT_INTERVAL = 5

STATUS_NAMES = {
    1: "RUN",
    2: "IDLE",
    3: "FAULT",
}


# ==========================================
# HELPERS
# ==========================================

def uint32(registers, low_index):
    return (
        registers[low_index]
        | (registers[low_index + 1] << 16)
    )


def create_telemetry(registers):
    r = registers

    parts_count = r[3] | (r[5] << 16)
    defective_count = uint32(r, 6)
    run_time = uint32(r, 8)
    planned_time = uint32(r, 10)
    oee_parts_count = uint32(r, 12)

    good_count = oee_parts_count - defective_count

    availability = (
        run_time / planned_time
        if planned_time > 0 else 0
    )

    performance = (
        oee_parts_count * IDEAL_CYCLE_TIME / run_time
        if run_time > 0 else 0
    )

    quality = (
        good_count / oee_parts_count
        if oee_parts_count > 0 else 0
    )

    oee = availability * performance * quality

    return {
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "vibration": r[0] / 100,
        "temperature": r[1] / 100,
        "current": r[2] / 100,
        "parts_count": parts_count,
        "status": STATUS_NAMES.get(r[4], "UNKNOWN"),
        "oee_parts_count": oee_parts_count,
        "defective_count": defective_count,
        "good_count": good_count,
        "run_time": run_time,
        "planned_time": planned_time,
        "availability": round(availability * 100, 2),
        "performance": round(performance * 100, 2),
        "quality": round(quality * 100, 2),
        "oee": round(oee * 100, 2),
    }


# ==========================================
# MAIN
# ==========================================

def main():
    global mqtt_connected
    mqtt_connected = False
    command_queue = queue.Queue()

    if not MQTT_USERNAME or not MQTT_PASSWORD:
        raise RuntimeError(
            "MQTT credentials are missing. Check project .env"
        )

    if not MQTT_CA_CERT.is_file():
        raise FileNotFoundError(
            f"MQTT CA certificate not found: {MQTT_CA_CERT}"
        )

    def on_connect(
        client,
        userdata,
        flags,
        reason_code,
        properties,
    ):
        global mqtt_connected

        mqtt_connected = not reason_code.is_failure

        if mqtt_connected:
            print("MQTT broker connected.", flush=True)
            client.subscribe("iiot/machine/control/set", qos=1)
            print("Subscribed to machine control topic.", flush=True)
        else:
            print(
                f"MQTT connection rejected: {reason_code}",
                flush=True,
            )

    def on_subscribe(client, userdata, mid, reason_code_list, properties):
        for reason_code in reason_code_list:
            if reason_code.is_failure:
                print(f"MQTT subscription rejected: {reason_code}", flush=True)
            else:
                print(f"MQTT subscription confirmed: {reason_code}", flush=True)

    def on_message(client, userdata, message):
        if message.topic != "iiot/machine/control/set":
            return

        command = message.payload.decode(
"utf-8"
, errors="replace").strip().upper()
        if command == "RESET":
            command_queue.put("RESET")
            print("Reset command queued.", flush=True)
        else:
            print(f"Unknown control command: {command}", flush=True)

    def on_disconnect(
        client,
        userdata,
        disconnect_flags,
        reason_code,
        properties,
    ):
        global mqtt_connected

        mqtt_connected = False

        print(
            f"MQTT disconnected: {reason_code}",
            flush=True,
        )

    mqtt_client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="iiot-modbus-gateway",
    )

    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message
    mqtt_client.on_subscribe = on_subscribe
    mqtt_client.on_disconnect = on_disconnect

    mqtt_client.username_pw_set(
        MQTT_USERNAME,
        MQTT_PASSWORD,
    )

    mqtt_client.tls_set(
        ca_certs=str(MQTT_CA_CERT),
    )

    mqtt_client.reconnect_delay_set(
        min_delay=1,
        max_delay=30,
    )

    modbus_client = ModbusTcpClient(
        MODBUS_HOST,
        port=MODBUS_PORT,
        timeout=3,
    )

    try:
        # Wait until MQTT broker is available.
        while True:
            try:
                mqtt_client.connect(
                    MQTT_HOST,
                    MQTT_PORT,
                    60,
                )
                break

            except (OSError, Exception) as error:
                print(
                    f"MQTT broker unavailable: {error}",
                    flush=True,
                )
                print(
                    f"Retrying in {RECONNECT_INTERVAL} seconds...",
                    flush=True,
                )
                time.sleep(RECONNECT_INTERVAL)

        mqtt_client.loop_start()

        # Wait until Modbus server is available.
        while True:
            try:
                if modbus_client.connect():
                    print(
                        "Modbus TCP connected.",
                        flush=True,
                    )
                    break

                print(
                    "Modbus TCP unavailable.",
                    flush=True,
                )

            except Exception as error:
                print(
                    f"Modbus connection error: {error}",
                    flush=True,
                )

            print(
                f"Retrying in {RECONNECT_INTERVAL} seconds...",
                flush=True,
            )
            time.sleep(RECONNECT_INTERVAL)

        print("OEE Gateway started.\n", flush=True)

        # Main telemetry loop.
        while True:
            try:
                if not modbus_client.connected:
                    print(
                        "Modbus connection lost. Reconnecting...",
                        flush=True,
                    )

                    modbus_client.close()

                    if not modbus_client.connect():
                        time.sleep(RECONNECT_INTERVAL)
                        continue

                    print(
                        "Modbus TCP reconnected.",
                        flush=True,
                    )

                try:
                    command = command_queue.get_nowait()
                except queue.Empty:
                    command = None

                if command == "RESET":
                    try:
                        reset_result = modbus_client.write_register(
                            address=14,
                            value=1,
                            slave=1,
                        )
                        if reset_result.isError():
                            print("Modbus reset command failed.", flush=True)
                            command_queue.put(command)
                        else:
                            print("Reset command sent to simulator.", flush=True)
                    except Exception:
                        command_queue.put(command)
                        raise

                result = modbus_client.read_holding_registers(
                    address=0,
                    count=14,
                    slave=1,
                )

                if result.isError():
                    print(
                        f"Modbus read error: {result}",
                        flush=True,
                    )
                    time.sleep(RECONNECT_INTERVAL)
                    continue

                if len(result.registers) != 14:
                    print(
                        "ERROR: Invalid Modbus register count.",
                        flush=True,
                    )
                    time.sleep(RECONNECT_INTERVAL)
                    continue

                telemetry = create_telemetry(
                    result.registers
                )

                payload = json.dumps(
                    telemetry,
                    ensure_ascii=False,
                )

                if not mqtt_connected:
                    print(
                        "MQTT unavailable. Waiting for reconnection...",
                        flush=True,
                    )
                    time.sleep(RECONNECT_INTERVAL)
                    continue

                message = mqtt_client.publish(
                    MQTT_TOPIC,
                    payload,
                    qos=1,
                )

                message.wait_for_publish(timeout=5)

                if message.is_published():
                    print(
                        "MQTT:",
                        payload,
                        flush=True,
                    )
                else:
                    print(
                        "MQTT publish not confirmed.",
                        flush=True,
                    )

                time.sleep(UPDATE_INTERVAL)

            except (
                OSError,
                ConnectionError,
                TimeoutError,
            ) as error:
                print(
                    f"Communication error: {error}",
                    flush=True,
                )

                modbus_client.close()
                time.sleep(RECONNECT_INTERVAL)

            except Exception as error:
                print(
                    f"Gateway error: {type(error).__name__}: {error}",
                    flush=True,
                )

                modbus_client.close()
                time.sleep(RECONNECT_INTERVAL)

    except KeyboardInterrupt:
        print("\nGateway stopped.", flush=True)

    finally:
        modbus_client.close()
        mqtt_client.disconnect()
        mqtt_client.loop_stop()


if __name__ == "__main__":
    main()
