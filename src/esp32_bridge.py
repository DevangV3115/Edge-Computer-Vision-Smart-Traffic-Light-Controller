
import json
import time
import paho.mqtt.client as mqtt


class ESP32Bridge:
    """Send traffic-light commands to the ESP32 through MQTT."""

    def __init__(self, broker_host, port=1883):
        self.broker_host = broker_host
        self.port = port
        self.topic = "traffic/signals"

        self.client = mqtt.Client(
            client_id=f"smart-traffic-{int(time.time())}"
        )

    def connect(self):
        """Connect to the MQTT broker."""
        try:
            self.client.connect(
                self.broker_host,
                self.port,
                keepalive=30
            )

            self.client.loop_start()

            # Wait up to 3 seconds for the connection.
            for _ in range(30):
                if self.client.is_connected():
                    print(
                        f"Connected to MQTT broker: "
                        f"{self.broker_host}:{self.port}"
                    )
                    return

                time.sleep(0.1)

            self.client.loop_stop()
            self.client.disconnect()

            raise ConnectionError(
                "MQTT connection timed out. Check the broker IP, "
                "port 1883, and whether the broker is running."
            )

        except OSError as error:
            raise ConnectionError(
                f"MQTT connection failed: {error}. "
                "Check the broker IP, port, and whether the broker is running."
            ) from error

    def send_signal(self, lane, signal, duration):
        """Publish a traffic-light command."""
        if not self.client.is_connected():
            raise ConnectionError("MQTT broker is disconnected.")

        payload = {
            "lane": int(lane),
            "signal": signal.upper(),
            "duration": int(duration)
        }

        result = self.client.publish(
            self.topic,
            json.dumps(payload),
            qos=1
        )

        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(
                f"Failed to publish MQTT command. Code: {result.rc}"
            )

        result.wait_for_publish(timeout=3)

        if not result.is_published():
            raise ConnectionError(
                "MQTT command was not confirmed as published."
            )

        print(
            f"\nMQTT sent: Lane {lane}, "
            f"{signal.upper()}, {duration}s"
        )

    def close(self):
        """Close the MQTT connection safely."""
        try:
            if self.client.is_connected():
                # Ask the controller to set all signals red.
                # The current firmware interprets a RED command
                # as an all-lanes-red state.
                info = self.client.publish(
                    self.topic,
                    json.dumps({
                        "lane": 1,
                        "signal": "RED",
                        "duration": 5
                    }),
                    qos=1
                )
                info.wait_for_publish(timeout=2)

        except (OSError, RuntimeError):
            pass

        finally:
            self.client.loop_stop()
            self.client.disconnect()
