#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/i2c.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_sntp.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "bt_audio.h"
#include "wearable_voice.h"
#include "mbedtls/base64.h"

#define WIFI_CONNECTED BIT0
#define I2C_PORT I2C_NUM_0
#define OLED_WIDTH 128
#define OLED_HEIGHT 64
#define OLED_PAGE_COUNT 8

static const char *TAG = "sage-wearable";
static EventGroupHandle_t wifi_events;
static httpd_handle_t setup_server;
static bool setup_mode;
static volatile bool listening;
static bool sntp_started;
static bool auto_connect_airpods;
static bool ptt_toggle_mode;
static uint8_t voice_capture_seconds = 8;
static uint8_t oled_contrast = 127;
static char wifi_ssid[33];
static char wifi_password[65];
static char sage_host[64];
static char sage_secret[129];
static char wearable_name[33] = "Sage Wearable";

extern const uint8_t wearable_html_start[] asm("_binary_wearable_html_start");
extern const uint8_t wearable_html_end[] asm("_binary_wearable_html_end");

static void start_setup_server(void);

static esp_err_t nvs_read_string(nvs_handle_t handle, const char *key, char *out, size_t size)
{
    size_t length = size;
    esp_err_t err = nvs_get_str(handle, key, out, &length);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        out[0] = '\0';
        return ESP_OK;
    }
    return err;
}

static esp_err_t load_settings(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open("wearable", NVS_READONLY, &handle);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        wifi_ssid[0] = '\0';
        wifi_password[0] = '\0';
        sage_host[0] = '\0';
        sage_secret[0] = '\0';
        return ESP_OK;
    }
    if (err != ESP_OK) {
        return err;
    }
    err = nvs_read_string(handle, "wifi_ssid", wifi_ssid, sizeof(wifi_ssid));
    if (err == ESP_OK) err = nvs_read_string(handle, "wifi_password", wifi_password, sizeof(wifi_password));
    if (err == ESP_OK) err = nvs_read_string(handle, "sage_host", sage_host, sizeof(sage_host));
    if (err == ESP_OK) err = nvs_read_string(handle, "sage_secret", sage_secret, sizeof(sage_secret));
    if (err == ESP_OK) {
        uint8_t value;
        if (nvs_get_u8(handle, "auto_connect", &value) == ESP_OK) auto_connect_airpods = value != 0;
        if (nvs_get_u8(handle, "ptt_toggle", &value) == ESP_OK) ptt_toggle_mode = value != 0;
        if (nvs_get_u8(handle, "voice_secs", &value) == ESP_OK && value >= 3 && value <= 8) voice_capture_seconds = value;
        if (nvs_get_u8(handle, "contrast", &value) == ESP_OK) oled_contrast = value;
        if (nvs_read_string(handle, "device_name", wearable_name, sizeof(wearable_name)) != ESP_OK) {
            strlcpy(wearable_name, "Sage Wearable", sizeof(wearable_name));
        }
    }
    nvs_close(handle);
    return err;
}

static esp_err_t save_settings(void)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open("wearable", NVS_READWRITE, &handle);
    if (err != ESP_OK) return err;
    err = nvs_set_str(handle, "wifi_ssid", wifi_ssid);
    if (err == ESP_OK) err = nvs_set_str(handle, "wifi_password", wifi_password);
    if (err == ESP_OK) err = nvs_set_str(handle, "sage_host", sage_host);
    if (err == ESP_OK) err = nvs_set_str(handle, "sage_secret", sage_secret);
    if (err == ESP_OK) err = nvs_set_u8(handle, "auto_connect", auto_connect_airpods ? 1 : 0);
    if (err == ESP_OK) err = nvs_set_u8(handle, "ptt_toggle", ptt_toggle_mode ? 1 : 0);
    if (err == ESP_OK) err = nvs_set_u8(handle, "voice_secs", voice_capture_seconds);
    if (err == ESP_OK) err = nvs_set_u8(handle, "contrast", oled_contrast);
    if (err == ESP_OK) err = nvs_set_str(handle, "device_name", wearable_name);
    if (err == ESP_OK) err = nvs_commit(handle);
    nvs_close(handle);
    return err;
}

static esp_err_t oled_command(uint8_t command)
{
    uint8_t data[] = {0x00, command};
    return i2c_master_write_to_device(I2C_PORT, CONFIG_SAGE_WEARABLE_OLED_ADDRESS,
                                      data, sizeof(data), pdMS_TO_TICKS(100));
}

static const uint8_t *oled_glyph(char character)
{
    static const uint8_t blank[5] = {0, 0, 0, 0, 0};
    static const uint8_t digits[10][5] = {
        {0x3e, 0x51, 0x49, 0x45, 0x3e}, {0x00, 0x42, 0x7f, 0x40, 0x00},
        {0x42, 0x61, 0x51, 0x49, 0x46}, {0x21, 0x41, 0x45, 0x4b, 0x31},
        {0x18, 0x14, 0x12, 0x7f, 0x10}, {0x27, 0x45, 0x45, 0x45, 0x39},
        {0x3c, 0x4a, 0x49, 0x49, 0x30}, {0x01, 0x71, 0x09, 0x05, 0x03},
        {0x36, 0x49, 0x49, 0x49, 0x36}, {0x06, 0x49, 0x49, 0x29, 0x1e},
    };
    static const uint8_t letters[26][5] = {
        {0x7e, 0x11, 0x11, 0x11, 0x7e}, {0x7f, 0x49, 0x49, 0x49, 0x36},
        {0x3e, 0x41, 0x41, 0x41, 0x22}, {0x7f, 0x41, 0x41, 0x22, 0x1c},
        {0x7f, 0x49, 0x49, 0x49, 0x41}, {0x7f, 0x09, 0x09, 0x09, 0x01},
        {0x3e, 0x41, 0x49, 0x49, 0x7a}, {0x7f, 0x08, 0x08, 0x08, 0x7f},
        {0x00, 0x41, 0x7f, 0x41, 0x00}, {0x20, 0x40, 0x41, 0x3f, 0x01},
        {0x7f, 0x08, 0x14, 0x22, 0x41}, {0x7f, 0x40, 0x40, 0x40, 0x40},
        {0x7f, 0x02, 0x0c, 0x02, 0x7f}, {0x7f, 0x04, 0x08, 0x10, 0x7f},
        {0x3e, 0x41, 0x41, 0x41, 0x3e}, {0x7f, 0x09, 0x09, 0x09, 0x06},
        {0x3e, 0x41, 0x51, 0x21, 0x5e}, {0x7f, 0x09, 0x19, 0x29, 0x46},
        {0x46, 0x49, 0x49, 0x49, 0x31}, {0x01, 0x01, 0x7f, 0x01, 0x01},
        {0x3f, 0x40, 0x40, 0x40, 0x3f}, {0x1f, 0x20, 0x40, 0x20, 0x1f},
        {0x3f, 0x40, 0x38, 0x40, 0x3f}, {0x63, 0x14, 0x08, 0x14, 0x63},
        {0x07, 0x08, 0x70, 0x08, 0x07}, {0x61, 0x51, 0x49, 0x45, 0x43},
    };
    static const uint8_t colon[5] = {0x00, 0x36, 0x36, 0x00, 0x00};
    static const uint8_t dash[5] = {0x08, 0x08, 0x08, 0x08, 0x08};
    static const uint8_t dot[5] = {0x00, 0x60, 0x60, 0x00, 0x00};
    static const uint8_t slash[5] = {0x20, 0x10, 0x08, 0x04, 0x02};

    if (character >= 'a' && character <= 'z') character -= 'a' - 'A';
    if (character >= 'A' && character <= 'Z') return letters[character - 'A'];
    if (character >= '0' && character <= '9') return digits[character - '0'];
    if (character == ':') return colon;
    if (character == '-') return dash;
    if (character == '.') return dot;
    if (character == '/') return slash;
    return blank;
}

static void oled_clear(void)
{
    uint8_t buffer[OLED_WIDTH + 1] = {0};
    buffer[0] = 0x40;
    for (uint8_t page = 0; page < OLED_PAGE_COUNT; ++page) {
        oled_command(0xb0 | page);
        oled_command(0x02);
        oled_command(0x10);
        i2c_master_write_to_device(I2C_PORT, CONFIG_SAGE_WEARABLE_OLED_ADDRESS,
                                   buffer, sizeof(buffer), pdMS_TO_TICKS(100));
    }
}

static void oled_text(const char *text)
{
    uint8_t buffer[OLED_WIDTH + 1] = {0};
    buffer[0] = 0x40;
    size_t column = 0;
    for (; *text && column + 6 <= OLED_WIDTH; ++text) {
        const uint8_t *glyph = oled_glyph(*text);
        for (size_t index = 0; index < 5; ++index) {
            buffer[column + 1 + index] = glyph[index];
        }
        column += 6;
    }
    oled_command(0xb0);
    oled_command(0x02);
    oled_command(0x10);
    i2c_master_write_to_device(I2C_PORT, CONFIG_SAGE_WEARABLE_OLED_ADDRESS,
                               buffer, sizeof(buffer), pdMS_TO_TICKS(100));
}

static void oled_init(void)
{
    i2c_config_t config = {
        .mode = I2C_MODE_MASTER,
        .sda_io_num = CONFIG_SAGE_WEARABLE_OLED_SDA,
        .scl_io_num = CONFIG_SAGE_WEARABLE_OLED_SCL,
        .sda_pullup_en = GPIO_PULLUP_ENABLE,
        .scl_pullup_en = GPIO_PULLUP_ENABLE,
        .master.clk_speed = 400000,
    };
    ESP_ERROR_CHECK(i2c_param_config(I2C_PORT, &config));
    ESP_ERROR_CHECK(i2c_driver_install(I2C_PORT, config.mode, 0, 0, 0));
    const uint8_t commands[] = {
        0xae, 0xd5, 0x80, 0xa8, 0x3f, 0xd3, 0x00, 0x40, 0x8d, 0x14,
        0x20, 0x00, 0xa1, 0xc8, 0xda, 0x12, 0x81, 0x7f, 0xd9, 0xf1,
        0xdb, 0x40, 0xa4, 0xa6, 0xaf,
    };
    for (size_t i = 0; i < sizeof(commands); ++i) {
        if (oled_command(commands[i]) != ESP_OK) {
            ESP_LOGW(TAG, "OLED not detected at 0x%02x", CONFIG_SAGE_WEARABLE_OLED_ADDRESS);
            return;
        }
    }
    oled_clear();
}

static void oled_status(const char *status)
{
    ESP_LOGI(TAG, "OLED: %s", status);
    oled_text(status);
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(wifi_events, WIFI_CONNECTED);
        esp_wifi_connect();
        oled_status("Wi-Fi reconnecting");
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(wifi_events, WIFI_CONNECTED);
        const ip_event_got_ip_t *event = (const ip_event_got_ip_t *)data;
        oled_status("Wi-Fi connected");
        ESP_LOGI(TAG, "Web UI available at http://" IPSTR "/", IP2STR(&event->ip_info.ip));
        if (!sntp_started) {
            esp_sntp_setoperatingmode(SNTP_OPMODE_POLL);
            esp_sntp_setservername(0, "pool.ntp.org");
            esp_sntp_init();
            sntp_started = true;
        }
    }
}

static void start_station(void)
{
    wifi_events = xEventGroupCreate();
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_sta() ? ESP_OK : ESP_FAIL);
    wifi_init_config_t wifi_config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&wifi_config));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL));
    wifi_config_t station = {0};
    strlcpy((char *)station.sta.ssid, wifi_ssid, sizeof(station.sta.ssid));
    strlcpy((char *)station.sta.password, wifi_password, sizeof(station.sta.password));
    station.sta.threshold.authmode = WIFI_AUTH_OPEN;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &station));
    ESP_ERROR_CHECK(esp_wifi_start());
    start_setup_server();
    ESP_ERROR_CHECK(esp_wifi_connect());
}

static bool setup_authorized(httpd_req_t *request)
{
    char header[192], decoded[96], credentials[80];
    size_t decoded_size = 0;
    size_t header_size = httpd_req_get_hdr_value_len(request, "Authorization");
    if (!header_size || header_size >= sizeof(header) ||
        httpd_req_get_hdr_value_str(request, "Authorization", header, sizeof(header)) != ESP_OK ||
        strncmp(header, "Basic ", 6) != 0) return false;
    if (mbedtls_base64_decode((unsigned char *)decoded, sizeof(decoded) - 1, &decoded_size,
                              (const unsigned char *)header + 6, strlen(header + 6)) != 0 ||
        decoded_size >= sizeof(decoded)) return false;
    decoded[decoded_size] = '\0';
    int expected_size = snprintf(credentials, sizeof(credentials), "sage:%s", CONFIG_SAGE_WEARABLE_AP_PASSWORD);
    if (expected_size < 0 || (size_t)expected_size >= sizeof(credentials) ||
        decoded_size != (size_t)expected_size) return false;
    unsigned char difference = 0;
    for (size_t i = 0; i < decoded_size; ++i) difference |= (unsigned char)decoded[i] ^ (unsigned char)credentials[i];
    return difference == 0;
}

static bool require_access(httpd_req_t *request)
{
    if (setup_authorized(request)) return true;
    httpd_resp_set_status(request, "401 Unauthorized");
    httpd_resp_set_type(request, "text/plain; charset=utf-8");
    httpd_resp_set_hdr(request, "WWW-Authenticate", "Basic realm=\"Sage wearable\", charset=\"UTF-8\"");
    httpd_resp_sendstr(request, "Wearable access passphrase required.");
    return false;
}

static bool request_body(httpd_req_t *request, char *body, size_t body_size)
{
    if (request->content_len >= body_size) return false;
    size_t received = 0;
    while (received < request->content_len) {
        int length = httpd_req_recv(request, body + received, request->content_len - received);
        if (length <= 0) return false;
        received += (size_t)length;
    }
    body[received] = '\0';
    return true;
}

static bool url_decode(const char *encoded, char *decoded, size_t decoded_size);

static esp_err_t form_value(const char *body, const char *key, char *out, size_t out_size)
{
    char encoded[256];
    if (httpd_query_key_value(body, key, encoded, sizeof(encoded)) != ESP_OK) return ESP_ERR_NOT_FOUND;
    return url_decode(encoded, out, out_size) ? ESP_OK : ESP_ERR_INVALID_SIZE;
}

static void json_escape(char *out, size_t out_size, const char *value)
{
    size_t used = 0;
    if (!out_size) return;
    for (const unsigned char *cursor = (const unsigned char *)(value ? value : ""); *cursor && used + 7 < out_size; ++cursor) {
        if (*cursor == '"' || *cursor == '\\') out[used++] = '\\';
        if (*cursor < 0x20) out[used++] = ' ';
        else out[used++] = (char)*cursor;
    }
    out[used] = '\0';
}

static esp_err_t setup_get(httpd_req_t *request)
{
    httpd_resp_set_type(request, "text/html; charset=utf-8");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    return httpd_resp_send(request, (const char *)wearable_html_start,
                           wearable_html_end - wearable_html_start);
}

static esp_err_t bluetooth_devices_get(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    /* Heap, not stack: the httpd task's stack is only a few KB, and a 4 KB local here overran it
     * and corrupted httpd's session table (crash in httpd_sess_clear_ctx, PC 0x0000001a). */
    const size_t size = 6144;
    char *devices = malloc(size);
    if (!devices) {
        httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Out of memory");
        return ESP_OK;
    }
    bt_audio_get_devices_json(devices, size);
    httpd_resp_set_type(request, "application/json");
    esp_err_t err = httpd_resp_send(request, devices, HTTPD_RESP_USE_STRLEN);
    free(devices);
    return err;
}

static esp_err_t bluetooth_status_get(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char status[400];
    bt_audio_get_status_json(status, sizeof(status));
    httpd_resp_set_type(request, "application/json");
    return httpd_resp_send(request, status, HTTPD_RESP_USE_STRLEN);
}

static void wifi_ip_text(char *out, size_t out_size)
{
    strlcpy(out, setup_mode ? "192.168.4.1" : "waiting", out_size);
    if (wifi_events && (xEventGroupGetBits(wifi_events) & WIFI_CONNECTED)) {
        esp_netif_t *netif = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
        esp_netif_ip_info_t info;
        if (netif && esp_netif_get_ip_info(netif, &info) == ESP_OK) {
            snprintf(out, out_size, IPSTR, IP2STR(&info.ip));
        }
    }
}

static esp_err_t api_status_get(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char bluetooth[500], voice[64], ip[24], name[100];
    bt_audio_get_status_json(bluetooth, sizeof(bluetooth));
    wearable_voice_status(voice, sizeof(voice));
    wifi_ip_text(ip, sizeof(ip));
    json_escape(name, sizeof(name), wearable_name);
    char response[900];
    snprintf(response, sizeof(response),
             "{\"wifi_connected\":%s,\"ip\":\"%s\",\"sage_configured\":%s,\"voice\":\"%s\",\"bluetooth\":%s,\"button_mode\":\"%s\",\"device_name\":\"%s\",\"auto_connect\":%s}",
             (setup_mode || (wifi_events && (xEventGroupGetBits(wifi_events) & WIFI_CONNECTED))) ? "true" : "false",
             ip, (sage_host[0] && sage_secret[0]) ? "true" : "false", voice,
             bluetooth, ptt_toggle_mode ? "toggle" : "hold", name,
             auto_connect_airpods ? "true" : "false");
    httpd_resp_set_type(request, "application/json");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    return httpd_resp_send(request, response, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t settings_get(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char ssid[100], host[180], name[100], response[500];
    json_escape(ssid, sizeof(ssid), wifi_ssid);
    json_escape(host, sizeof(host), sage_host);
    json_escape(name, sizeof(name), wearable_name);
    snprintf(response, sizeof(response),
             "{\"ssid\":\"%s\",\"host\":\"%s\",\"device_name\":\"%s\",\"button_mode\":\"%s\",\"capture_seconds\":%u,\"contrast\":%u,\"auto_connect\":%s,\"secret_configured\":%s}",
             ssid, host, name, ptt_toggle_mode ? "toggle" : "hold", voice_capture_seconds,
             oled_contrast, auto_connect_airpods ? "true" : "false", sage_secret[0] ? "true" : "false");
    httpd_resp_set_type(request, "application/json");
    httpd_resp_set_hdr(request, "Cache-Control", "no-store");
    return httpd_resp_send(request, response, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t settings_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char body[768] = {0};
    if (!request_body(request, body, sizeof(body))) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Settings request is too large or incomplete");
        return ESP_OK;
    }
    bool wifi_changed = false;
    char value[160];
    esp_err_t err;
    err = form_value(body, "ssid", value, sizeof(value));
    if (err == ESP_OK && value[0] && strcmp(value, wifi_ssid) != 0) {
        strlcpy(wifi_ssid, value, sizeof(wifi_ssid)); wifi_changed = true;
    } else if (err != ESP_OK && err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "password", value, sizeof(value));
    if (err == ESP_OK && value[0] && strcmp(value, wifi_password) != 0) {
        strlcpy(wifi_password, value, sizeof(wifi_password)); wifi_changed = true;
    } else if (err != ESP_OK && err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "host", value, sizeof(value));
    if (err == ESP_OK && value[0]) {
        if (strstr(value, "://") || strchr(value, '/') || strchr(value, ':') || strpbrk(value, " \t\r\n")) goto invalid;
        strlcpy(sage_host, value, sizeof(sage_host));
    } else if (err != ESP_OK && err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "secret", value, sizeof(value));
    if (err == ESP_OK && value[0]) strlcpy(sage_secret, value, sizeof(sage_secret));
    else if (err != ESP_OK && err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "device_name", value, sizeof(value));
    if (err == ESP_OK && value[0]) strlcpy(wearable_name, value, sizeof(wearable_name));
    else if (err != ESP_OK && err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "button_mode", value, sizeof(value));
    if (err == ESP_OK) ptt_toggle_mode = strcmp(value, "toggle") == 0;
    else if (err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "auto_connect", value, sizeof(value));
    if (err == ESP_OK) auto_connect_airpods = strcmp(value, "1") == 0 || strcmp(value, "true") == 0;
    else if (err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "capture_seconds", value, sizeof(value));
    if (err == ESP_OK) {
        char *end = NULL; long parsed = strtol(value, &end, 10);
        if (!end || *end || parsed < 3 || parsed > 8) goto invalid;
        voice_capture_seconds = (uint8_t)parsed;
    } else if (err != ESP_ERR_NOT_FOUND) goto invalid;
    err = form_value(body, "contrast", value, sizeof(value));
    if (err == ESP_OK) {
        char *end = NULL; long parsed = strtol(value, &end, 10);
        if (!end || *end || parsed < 16 || parsed > 255) goto invalid;
        oled_contrast = (uint8_t)parsed;
    } else if (err != ESP_ERR_NOT_FOUND) goto invalid;
    if (save_settings() != ESP_OK) {
        httpd_resp_send_err(request, HTTPD_500_INTERNAL_SERVER_ERROR, "Could not save wearable settings");
        return ESP_OK;
    }
    bt_audio_set_auto_connect(auto_connect_airpods);
    bt_audio_set_name(wearable_name);
    wearable_voice_configure(sage_host, sage_secret);
    wearable_voice_set_max_seconds(voice_capture_seconds);
    oled_command(0x81); oled_command(oled_contrast);
    if (wifi_changed) {
        httpd_resp_sendstr(request, "Settings saved. Restarting to connect to the new Wi-Fi network…");
        vTaskDelay(pdMS_TO_TICKS(700));
        esp_restart();
        return ESP_OK;
    }
    httpd_resp_set_type(request, "text/plain; charset=utf-8");
    return httpd_resp_sendstr(request, "Settings saved to the wearable.");
invalid:
    httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Check the Wi-Fi, host, passphrase, and setting values");
    return ESP_OK;
}

static esp_err_t ptt_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char body[48] = {0}, value[8] = {0};
    if (!request_body(request, body, sizeof(body)) || form_value(body, "active", value, sizeof(value)) != ESP_OK) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Expected active=1 or active=0");
        return ESP_OK;
    }
    bool active = strcmp(value, "1") == 0 || strcmp(value, "true") == 0;
    if (active && (!sage_host[0] || !sage_secret[0] || !wifi_events ||
                   !(xEventGroupGetBits(wifi_events) & WIFI_CONNECTED))) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Connect Wi-Fi and configure Sage before speaking");
        return ESP_OK;
    }
    listening = active;
    bt_audio_set_push_to_talk(active);
    return httpd_resp_sendstr(request, active ? "Listening started" : "Recording sent to Sage");
}

static esp_err_t reboot_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    httpd_resp_sendstr(request, "Restarting wearable");
    vTaskDelay(pdMS_TO_TICKS(300));
    esp_restart();
    return ESP_OK;
}

static esp_err_t bluetooth_scan_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    bt_audio_scan();
    return httpd_resp_sendstr(request, "Bluetooth scan started");
}

static int hex_value(char character)
{
    if (character >= '0' && character <= '9') return character - '0';
    if (character >= 'a' && character <= 'f') return character - 'a' + 10;
    if (character >= 'A' && character <= 'F') return character - 'A' + 10;
    return -1;
}

static bool url_decode(const char *encoded, char *decoded, size_t decoded_size)
{
    size_t output = 0;
    for (size_t input = 0; encoded[input]; ++input) {
        if (output + 1 >= decoded_size) return false;
        if (encoded[input] == '%') {
            if (!encoded[input + 1] || !encoded[input + 2]) return false;
            int high = hex_value(encoded[input + 1]);
            int low = hex_value(encoded[input + 2]);
            if (high < 0 || low < 0) return false;
            decoded[output++] = (char)((high << 4) | low);
            input += 2;
        } else if (encoded[input] == '+') {
            decoded[output++] = ' ';
        } else {
            decoded[output++] = encoded[input];
        }
    }
    decoded[output] = '\0';
    return true;
}

static esp_err_t bluetooth_connect_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    char body[64] = {0};
    if (request->content_len == 0 || request->content_len >= sizeof(body)) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Missing Bluetooth address");
        return ESP_OK;
    }
    size_t received = 0;
    while (received < request->content_len) {
        int length = httpd_req_recv(request, body + received,
                                    request->content_len - received);
        if (length <= 0) {
            httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST,
                                "Could not read Bluetooth address");
            return ESP_OK;
        }
        received += (size_t)length;
    }
    body[received] = '\0';
    char encoded_address[32] = {0};
    char address[18] = {0};
    if (httpd_query_key_value(body, "address", encoded_address,
                              sizeof(encoded_address)) != ESP_OK ||
        !url_decode(encoded_address, address, sizeof(address)) ||
        !bt_audio_connect_device(address)) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Invalid Bluetooth address");
        return ESP_OK;
    }
    return httpd_resp_sendstr(request, "Connecting Bluetooth profiles");
}

static esp_err_t bluetooth_disconnect_post(httpd_req_t *request)
{
    if (!require_access(request)) return ESP_OK;
    bt_audio_disconnect_device();
    return httpd_resp_sendstr(request, "Disconnecting headset");
}

static esp_err_t setup_post(httpd_req_t *request)
{
    return settings_post(request);
}

static void start_setup_ap(void)
{
    setup_mode = true;
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_ap() ? ESP_OK : ESP_FAIL);
    wifi_init_config_t config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&config));
    wifi_config_t ap = {0};
    strlcpy((char *)ap.ap.ssid, "Sage-Wearable-Setup", sizeof(ap.ap.ssid));
    strlcpy((char *)ap.ap.password, CONFIG_SAGE_WEARABLE_AP_PASSWORD, sizeof(ap.ap.password));
    ap.ap.authmode = WIFI_AUTH_WPA2_PSK;
    ap.ap.max_connection = 2;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap));
    ESP_ERROR_CHECK(esp_wifi_start());
    start_setup_server();
    oled_status("Setup: 192.168.4.1");
    ESP_LOGI(TAG, "Setup AP Sage-Wearable-Setup; open http://192.168.4.1/");
}

static void start_setup_server(void)
{
    httpd_config_t server_config = HTTPD_DEFAULT_CONFIG();
    server_config.stack_size = 8192;          /* setup_post alone keeps ~800 bytes of buffers on the stack */
    server_config.max_uri_handlers = 16;
    server_config.lru_purge_enable = true;    /* the page polls every 2 s; drop the oldest idle connection instead of failing */
    ESP_ERROR_CHECK(httpd_start(&setup_server, &server_config));
    httpd_uri_t get = {.uri = "/", .method = HTTP_GET, .handler = setup_get};
    httpd_uri_t post = {.uri = "/", .method = HTTP_POST, .handler = setup_post};
    httpd_uri_t bluetooth_status = {
        .uri = "/bluetooth/status", .method = HTTP_GET, .handler = bluetooth_status_get
    };
    httpd_uri_t bluetooth_scan = {
        .uri = "/bluetooth/scan", .method = HTTP_POST, .handler = bluetooth_scan_post
    };
    httpd_uri_t bluetooth_devices = {
        .uri = "/bluetooth/devices", .method = HTTP_GET, .handler = bluetooth_devices_get
    };
    httpd_uri_t bluetooth_connect = {
        .uri = "/bluetooth/connect", .method = HTTP_POST, .handler = bluetooth_connect_post
    };
    httpd_uri_t bluetooth_disconnect = {
        .uri = "/bluetooth/disconnect", .method = HTTP_POST, .handler = bluetooth_disconnect_post
    };
    httpd_uri_t settings_get_uri = {
        .uri = "/api/settings", .method = HTTP_GET, .handler = settings_get
    };
    httpd_uri_t settings_post_uri = {
        .uri = "/api/settings", .method = HTTP_POST, .handler = settings_post
    };
    httpd_uri_t api_status = {
        .uri = "/api/status", .method = HTTP_GET, .handler = api_status_get
    };
    httpd_uri_t ptt = {
        .uri = "/api/ptt", .method = HTTP_POST, .handler = ptt_post
    };
    httpd_uri_t reboot = {
        .uri = "/api/reboot", .method = HTTP_POST, .handler = reboot_post
    };
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &get));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &post));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &bluetooth_status));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &bluetooth_scan));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &bluetooth_devices));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &bluetooth_connect));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &bluetooth_disconnect));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &settings_get_uri));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &settings_post_uri));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &api_status));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &ptt));
    ESP_ERROR_CHECK(httpd_register_uri_handler(setup_server, &reboot));
}

static void button_task(void *arg)
{
    gpio_config_t button = {
        .pin_bit_mask = 1ULL << CONFIG_SAGE_WEARABLE_BUTTON_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&button));
    bool previous = false;
    for (;;) {
        bool pressed = gpio_get_level(CONFIG_SAGE_WEARABLE_BUTTON_GPIO) == 0;
        if (pressed != previous) {
            previous = pressed;
            if (ptt_toggle_mode) {
                if (pressed) listening = !listening;
            } else {
                listening = pressed;
            }
            if (pressed || !ptt_toggle_mode) {
                bt_audio_set_push_to_talk(listening);
                oled_status(listening ? "Listening" : "Ready");
                ESP_LOGI(TAG, "Push-to-talk %s", listening ? "started" : "stopped");
            }
        }
        vTaskDelay(pdMS_TO_TICKS(30));
    }
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    ESP_ERROR_CHECK(load_settings());
    oled_init();
    oled_command(0x81); oled_command(oled_contrast);
    wearable_voice_init();
    wearable_voice_configure(sage_host, sage_secret);
    wearable_voice_set_max_seconds(voice_capture_seconds);
    bt_audio_start();
    bt_audio_set_name(wearable_name);
    bt_audio_set_auto_connect(auto_connect_airpods);
    xTaskCreate(button_task, "button", 3072, NULL, 5, NULL);
    if (wifi_ssid[0] && sage_host[0] && sage_secret[0]) {
        start_station();
        oled_status("Ready");
    } else {
        setup_mode = true;
        start_setup_ap();
    }
}
