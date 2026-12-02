idf_component_register(
    SRCS "main.c" "bt_audio.c" "wearable_voice.c"
    EMBED_TXTFILES "wearable.html"
    INCLUDE_DIRS "."
    PRIV_REQUIRES bt driver esp_event esp_http_client esp_http_server esp_netif esp_wifi lwip mbedtls nvs_flash
)
