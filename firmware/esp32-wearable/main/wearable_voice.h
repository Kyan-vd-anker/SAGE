#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void wearable_voice_init(void);
void wearable_voice_configure(const char *host, const char *secret);
void wearable_voice_set_max_seconds(uint8_t seconds);
void wearable_voice_set_listening(bool active);
void wearable_voice_input(const uint8_t *pcm, uint32_t length);
uint32_t wearable_voice_output(uint8_t *pcm, uint32_t length);
void wearable_voice_status(char *out, size_t out_size);

