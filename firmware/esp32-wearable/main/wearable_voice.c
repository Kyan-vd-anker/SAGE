#include "wearable_voice.h"

#include <stdio.h>
#include <string.h>
#include <time.h>

#include "esp_http_client.h"
#include "esp_log.h"
#include "mbedtls/md.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SAGE_VOICE_PATH "/api/voice/ask"
#define SAGE_VOICE_URL_MAX 144
#define HFP_RATE 8000
#define MAX_CAPTURE_SECONDS 8
#define CAPTURE_BYTES (HFP_RATE * 2 * MAX_CAPTURE_SECONDS)
#define PLAYBACK_SAMPLES 16000

static const char *TAG = "sage-wearable-voice";
static uint8_t capture_pcm[CAPTURE_BYTES];
static size_t capture_size;
static size_t capture_limit = CAPTURE_BYTES;
static bool recording;
static bool uploading;
static bool ptt_requested;
static char sage_host[64];
static char sage_secret[129];
static char voice_state[32] = "Ready";
static int16_t playback[PLAYBACK_SAMPLES];
static size_t playback_read;
static size_t playback_write;
static size_t playback_count;
static bool response_has_low_byte;
static uint8_t response_low_byte;
static unsigned response_phase;
static portMUX_TYPE audio_mux = portMUX_INITIALIZER_UNLOCKED;

static void state_set(const char *text)
{
    portENTER_CRITICAL(&audio_mux);
    snprintf(voice_state, sizeof(voice_state), "%s", text);
    portEXIT_CRITICAL(&audio_mux);
}

static void state_set_locked(const char *text)
{
    snprintf(voice_state, sizeof(voice_state), "%s", text);
}

void wearable_voice_init(void)
{
    capture_size = 0;
    capture_limit = CAPTURE_BYTES;
    recording = false;
    uploading = false;
    ptt_requested = false;
    playback_read = playback_write = playback_count = 0;
    response_has_low_byte = false;
    response_phase = 0;
}

void wearable_voice_configure(const char *host, const char *secret)
{
    portENTER_CRITICAL(&audio_mux);
    snprintf(sage_host, sizeof(sage_host), "%s", host ? host : "");
    snprintf(sage_secret, sizeof(sage_secret), "%s", secret ? secret : "");
    portEXIT_CRITICAL(&audio_mux);
}

void wearable_voice_set_max_seconds(uint8_t seconds)
{
    if (seconds < 3) seconds = 3;
    if (seconds > MAX_CAPTURE_SECONDS) seconds = MAX_CAPTURE_SECONDS;
    portENTER_CRITICAL(&audio_mux);
    capture_limit = (size_t)seconds * HFP_RATE * 2;
    portEXIT_CRITICAL(&audio_mux);
}

void wearable_voice_input(const uint8_t *pcm, uint32_t length)
{
    if (!pcm || !length) return;
    portENTER_CRITICAL(&audio_mux);
    if (recording && !uploading) {
        size_t available = capture_limit - capture_size;
        size_t count = length < available ? length : available;
        count &= ~(size_t)1;
        if (count) {
            memcpy(capture_pcm + capture_size, pcm, count);
            capture_size += count;
        }
        if (capture_size >= capture_limit) {
            state_set_locked("Max length reached");
        }
    }
    portEXIT_CRITICAL(&audio_mux);
}

static void add_playback_sample(int16_t sample)
{
    if (playback_count == PLAYBACK_SAMPLES) return;
    playback[playback_write] = sample;
    playback_write = (playback_write + 1) % PLAYBACK_SAMPLES;
    playback_count++;
}

static esp_err_t response_event(esp_http_client_event_t *event)
{
    if (event->event_id != HTTP_EVENT_ON_DATA || !event->data || event->data_len <= 0 ||
        esp_http_client_get_status_code(event->client) != 200) return ESP_OK;

    const uint8_t *bytes = (const uint8_t *)event->data;
    size_t length = (size_t)event->data_len;
    portENTER_CRITICAL(&audio_mux);
    state_set_locked("Sage is speaking");
    portEXIT_CRITICAL(&audio_mux);
    for (size_t i = 0; i < length; ++i) {
        if (!response_has_low_byte) {
            response_low_byte = bytes[i];
            response_has_low_byte = true;
            continue;
        }
        int16_t sample = (int16_t)((uint16_t)response_low_byte | ((uint16_t)bytes[i] << 8));
        response_has_low_byte = false;
        /* Sage replies at 16 kHz; HFP CVSD carries 8 kHz. Keep alternating samples. */
        if ((response_phase++ & 1U) == 0) {
            /* Keep the complete reply if Sage streams speech faster than HFP plays it.
             * Never wait inside the critical section: the Bluetooth callback must be able
             * to drain this ring while the HTTP client waits for room. */
            unsigned stalled_ms = 0;
            for (;;) {
                portENTER_CRITICAL(&audio_mux);
                bool room = playback_count < PLAYBACK_SAMPLES;
                if (room) add_playback_sample(sample);
                portEXIT_CRITICAL(&audio_mux);
                if (room) break;
                if (stalled_ms >= 15000) {
                    state_set("Headset playback stalled");
                    return ESP_FAIL;
                }
                vTaskDelay(pdMS_TO_TICKS(10));
                stalled_ms += 10;
            }
        }
    }
    return ESP_OK;
}

static void bytes_to_hex(const uint8_t *input, size_t length, char *output)
{
    static const char digits[] = "0123456789abcdef";
    for (size_t i = 0; i < length; ++i) {
        output[i * 2] = digits[input[i] >> 4];
        output[i * 2 + 1] = digits[input[i] & 15];
    }
    output[length * 2] = '\0';
}

static esp_err_t sign_request(const char *secret, const char *timestamp, const uint8_t *body,
                              size_t body_size, char signature[65])
{
    uint8_t body_hash[32], mac[32];
    char body_hash_hex[65], message[300];
    const mbedtls_md_info_t *sha256 = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    if (!sha256 || mbedtls_md(sha256, body, body_size, body_hash) != 0) return ESP_FAIL;
    bytes_to_hex(body_hash, sizeof(body_hash), body_hash_hex);
    int written = snprintf(message, sizeof(message), "%s.POST.%s.%s", timestamp,
                           SAGE_VOICE_PATH, body_hash_hex);
    if (written < 0 || (size_t)written >= sizeof(message) || !secret[0] ||
        mbedtls_md_hmac(sha256, (const unsigned char *)secret, strlen(secret),
                        (const unsigned char *)message, (size_t)written, mac) != 0) return ESP_FAIL;
    bytes_to_hex(mac, sizeof(mac), signature);
    return ESP_OK;
}

static void upload_task(void *arg)
{
    (void)arg;
    char host[sizeof(sage_host)], secret[sizeof(sage_secret)];
    size_t body_size;
    portENTER_CRITICAL(&audio_mux);
    snprintf(host, sizeof(host), "%s", sage_host);
    snprintf(secret, sizeof(secret), "%s", sage_secret);
    body_size = capture_size;
    playback_read = playback_write = playback_count = 0;
    response_has_low_byte = false;
    response_phase = 0;
    portEXIT_CRITICAL(&audio_mux);

    if (body_size < HFP_RATE * 2 / 3) {
        ESP_LOGW(TAG, "Discarding short microphone capture (%u bytes)", (unsigned)body_size);
        state_set("Ready");
        goto done;
    }
    if (!host[0] || !secret[0]) {
        ESP_LOGE(TAG, "Set the Sage host and voice secret in the phone settings first");
        state_set("Set Sage settings");
        goto done;
    }
    time_t now = time(NULL);
    if (now < 1700000000) {
        ESP_LOGE(TAG, "Clock is not set; signed voice requests need network time");
        state_set("Clock not set");
        goto done;
    }

    char url[SAGE_VOICE_URL_MAX], timestamp[20], signature[65];
    if (strstr(host, "://") || strchr(host, '/') ||
        snprintf(url, sizeof(url), "http://%s:8002%s", host, SAGE_VOICE_PATH) >= (int)sizeof(url)) {
        ESP_LOGE(TAG, "Use a host name or IP only, without scheme or path");
        state_set("Invalid Sage host");
        goto done;
    }
    snprintf(timestamp, sizeof(timestamp), "%lld", (long long)now);
    if (sign_request(secret, timestamp, capture_pcm, body_size, signature) != ESP_OK) {
        ESP_LOGE(TAG, "Could not sign voice request");
        state_set("Signing failed");
        goto done;
    }

    esp_http_client_config_t config = {
        .url = url,
        .timeout_ms = 120000,
        .buffer_size = 4096,
        .buffer_size_tx = 4096,
        .event_handler = response_event,
        .keep_alive_enable = false,
    };
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (!client) {
        state_set("Network error");
        goto done;
    }
    esp_http_client_set_method(client, HTTP_METHOD_POST);
    esp_http_client_set_header(client, "Content-Type", "application/octet-stream");
    esp_http_client_set_header(client, "X-Sage-Format", "s16le;rate=8000;channels=1");
    esp_http_client_set_header(client, "X-Sage-Time", timestamp);
    esp_http_client_set_header(client, "X-Sage-Sig", signature);
    esp_http_client_set_post_field(client, (const char *)capture_pcm, (int)body_size);
    state_set("Sending to Sage");
    esp_err_t err = esp_http_client_perform(client);
    int status = err == ESP_OK ? esp_http_client_get_status_code(client) : -1;
    if (err != ESP_OK || (status != 200 && status != 204)) {
        ESP_LOGE(TAG, "Sage voice request failed: %s, HTTP %d", esp_err_to_name(err), status);
        state_set(status == 403 ? "Sage denied device" : "Sage connection error");
    } else if (status == 204) {
        ESP_LOGI(TAG, "Sage did not detect speech");
        state_set("No speech detected");
    } else {
        ESP_LOGI(TAG, "Sage voice reply received");
        state_set("Sage reply ready");
    }
    esp_http_client_cleanup(client);

done:
    memset(capture_pcm, 0, body_size);
    portENTER_CRITICAL(&audio_mux);
    capture_size = 0;
    recording = false;
    uploading = false;
    ptt_requested = false;
    portEXIT_CRITICAL(&audio_mux);
    vTaskDelete(NULL);
}

void wearable_voice_set_listening(bool active)
{
    bool start_upload = false;
    portENTER_CRITICAL(&audio_mux);
    if (active) {
        ptt_requested = true;
        if (!uploading) {
            capture_size = 0;
            recording = true;
            state_set_locked("Listening");
        } else {
            state_set_locked("Busy");
        }
    } else if (recording) {
        recording = false;
        ptt_requested = false;
        if (capture_size >= HFP_RATE * 2 / 3 && !uploading) {
            uploading = true;
            start_upload = true;
        } else {
            state_set_locked("Ready");
        }
    }
    portEXIT_CRITICAL(&audio_mux);
    if (start_upload) {
        if (xTaskCreate(upload_task, "sage_voice_upload", 7168, NULL, 5, NULL) != pdPASS) {
            portENTER_CRITICAL(&audio_mux);
            uploading = false;
            capture_size = 0;
            state_set_locked("Not enough memory");
            portEXIT_CRITICAL(&audio_mux);
        }
    }
}

uint32_t wearable_voice_output(uint8_t *pcm, uint32_t length)
{
    if (!pcm) return 0;
    memset(pcm, 0, length);
    portENTER_CRITICAL(&audio_mux);
    size_t samples = length / 2;
    for (size_t i = 0; i < samples && playback_count; ++i) {
        int16_t sample = playback[playback_read];
        pcm[i * 2] = (uint8_t)(sample & 0xff);
        pcm[i * 2 + 1] = (uint8_t)(((uint16_t)sample >> 8) & 0xff);
        playback_read = (playback_read + 1) % PLAYBACK_SAMPLES;
        playback_count--;
    }
    portEXIT_CRITICAL(&audio_mux);
    return length;
}

void wearable_voice_status(char *out, size_t out_size)
{
    if (!out || !out_size) return;
    portENTER_CRITICAL(&audio_mux);
    snprintf(out, out_size, "%s", voice_state);
    portEXIT_CRITICAL(&audio_mux);
}

