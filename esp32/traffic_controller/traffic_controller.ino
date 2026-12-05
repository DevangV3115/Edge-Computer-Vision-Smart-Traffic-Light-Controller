
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <string.h>

// ========== 1. WIFI SETTINGS ==========
const char* WIFI_SSID = "GLA";
const char* WIFI_PASSWORD = "GLACAMPUS";

// Your laptop's Wi-Fi IPv4 address, NOT 127.0.0.1
const char* MQTT_BROKER = "172.16.179.60";
const uint16_t MQTT_PORT = 1883;

const char* MQTT_SIGNAL_TOPIC = "traffic/signals";
const char* MQTT_STATUS_TOPIC = "traffic/status";

// ========== 2. LED PIN MAPPING ==========
// Order in each row: RED, YELLOW, GREEN

struct LanePins {
  uint8_t red;
  uint8_t yellow;
  uint8_t green;
};

LanePins lanePins[4] = {
  {13, 14, 4},    // Lane 1 - NORTH
  {18, 19, 21},   // Lane 2 - SOUTH
  {22, 23, 25},   // Lane 3 - EAST
  {26, 27, 32}    // Lane 4 - WEST
};

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

bool commandActive = false;
unsigned long commandEndsAt = 0;
unsigned long lastReconnectAttempt = 0;

// ========== 3. TRAFFIC LIGHT FUNCTIONS ==========

void setAllRed() {
  for (int i = 0; i < 4; i++) {
    digitalWrite(lanePins[i].red, HIGH);
    digitalWrite(lanePins[i].yellow, LOW);
    digitalWrite(lanePins[i].green, LOW);
  }
}

void setLaneSignal(int lane, const char* signal) {
  // Start with every lane red
  setAllRed();

  int index = lane - 1;

  if (index < 0 || index >= 4) {
    return;
  }

  if (strcmp(signal, "GREEN") == 0) {
    digitalWrite(lanePins[index].red, LOW);
    digitalWrite(lanePins[index].green, HIGH);
  }
  else if (strcmp(signal, "YELLOW") == 0) {
    digitalWrite(lanePins[index].red, LOW);
    digitalWrite(lanePins[index].yellow, HIGH);
  }
  // For RED, all lanes remain red.
}

// ========== 4. MQTT MESSAGE CALLBACK ==========

void mqttCallback(char* topic, byte* payload, unsigned int length) {
  if (strcmp(topic, MQTT_SIGNAL_TOPIC) != 0) {
    return;
  }

  char message[256];

  if (length == 0 || length >= sizeof(message)) {
    Serial.println("Rejected: MQTT message too large or empty.");
    return;
  }

  memcpy(message, payload, length);
  message[length] = '\0';

  StaticJsonDocument<256> doc;

  DeserializationError error = deserializeJson(doc, message);

  if (error) {
    Serial.print("Invalid JSON: ");
    Serial.println(error.c_str());
    return;
  }

  int lane = doc["lane"] | 0;
  const char* signal = doc["signal"] | "";
  int duration = doc["duration"] | 0;

  // Validate command before changing any LEDs
  if (lane < 1 || lane > 4 ||
      duration < 1 || duration > 300) {
    Serial.println("Rejected: invalid lane or duration.");
    return;
  }

  if (strcmp(signal, "RED") != 0 &&
      strcmp(signal, "YELLOW") != 0 &&
      strcmp(signal, "GREEN") != 0) {
    Serial.println("Rejected: invalid signal.");
    return;
  }

  // Apply the command
  setLaneSignal(lane, signal);

  commandActive = true;
  commandEndsAt = millis() + (unsigned long)duration * 1000UL;

  Serial.printf(
    "Received: Lane %d | %s | %d seconds\n",
    lane, signal, duration
  );

  // Publish confirmation for monitoring
  StaticJsonDocument<160> status;

  status["lane"] = lane;
  status["signal"] = signal;
  status["duration"] = duration;

  char output[160];
  size_t written = serializeJson(status, output, sizeof(output));

  if (written > 0) {
    mqtt.publish(MQTT_STATUS_TOPIC, output);
  }
}

// ========== 5. WIFI CONNECTION ==========

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("Connecting to Wi-Fi");

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println();
  Serial.println("Wi-Fi connected!");
  Serial.print("ESP32 IP address: ");
  Serial.println(WiFi.localIP());
}

// ========== 6. MQTT CONNECTION ==========

bool connectMQTT() {
  String clientId =
    "SmartTrafficESP32-" +
    String((uint32_t)ESP.getEfuseMac(), HEX);

  Serial.print("Connecting to MQTT broker... ");

  if (mqtt.connect(clientId.c_str())) {
    Serial.println("connected!");

    if (mqtt.subscribe(MQTT_SIGNAL_TOPIC)) {
      Serial.print("Subscribed to: ");
      Serial.println(MQTT_SIGNAL_TOPIC);
    } else {
      Serial.println("Subscription failed.");
      mqtt.disconnect();
      return false;
    }

    return true;
  }

  Serial.print("Connection failed. MQTT state: ");
  Serial.println(mqtt.state());

  return false;
}

// ========== 7. SETUP ==========

void setup() {
  Serial.begin(115200);

  // Configure all 12 LED pins
  for (int i = 0; i < 4; i++) {
    pinMode(lanePins[i].red, OUTPUT);
    pinMode(lanePins[i].yellow, OUTPUT);
    pinMode(lanePins[i].green, OUTPUT);
  }

  // Safe initial state
  setAllRed();

  mqtt.setServer(MQTT_BROKER, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(3);

  connectWiFi();
}

// ========== 8. MAIN LOOP ==========

void loop() {
  // If Wi-Fi is lost, return to all red
  if (WiFi.status() != WL_CONNECTED) {
    setAllRed();
    commandActive = false;

    WiFi.reconnect();
    delay(500);
    return;
  }

  // Reconnect MQTT when disconnected
  if (!mqtt.connected()) {
    setAllRed();
    commandActive = false;

    unsigned long now = millis();

    if (now - lastReconnectAttempt >= 5000) {
      lastReconnectAttempt = now;
      connectMQTT();
    }

    delay(10);
    return;
  }

  // Process incoming MQTT messages
  mqtt.loop();

  // Expired command: return to all red
  if (commandActive &&
      (long)(millis() - commandEndsAt) >= 0) {

    setAllRed();
    commandActive = false;

    Serial.println(
      "Command expired: all lanes RED."
    );
  }
}
