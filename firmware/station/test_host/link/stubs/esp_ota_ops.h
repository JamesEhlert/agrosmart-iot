#pragma once
#include <cstdint>
#include <cstddef>
typedef struct { uint32_t address; uint32_t size; char label[17]; int type; int subtype; } esp_partition_t;
typedef enum { ESP_OTA_IMG_NEW, ESP_OTA_IMG_PENDING_VERIFY, ESP_OTA_IMG_VALID, ESP_OTA_IMG_INVALID, ESP_OTA_IMG_ABORTED, ESP_OTA_IMG_UNDEFINED } esp_ota_img_states_t;
typedef struct { char version[32]; char project_name[32]; } esp_app_desc_t;
const esp_partition_t* esp_ota_get_running_partition(); const esp_partition_t* esp_ota_get_boot_partition(); const esp_partition_t* esp_ota_get_next_update_partition(const esp_partition_t*);
int esp_ota_get_state_partition(const esp_partition_t*, esp_ota_img_states_t*); int esp_ota_mark_app_valid_cancel_rollback(); int esp_ota_mark_app_invalid_rollback_and_reboot();
int esp_ota_set_boot_partition(const esp_partition_t*); int esp_ota_get_partition_description(const esp_partition_t*, esp_app_desc_t*); const esp_app_desc_t* esp_ota_get_app_description();
typedef uint32_t esp_ota_handle_t; int esp_ota_begin(const esp_partition_t*, size_t, esp_ota_handle_t*); int esp_ota_write(esp_ota_handle_t, const void*, size_t); int esp_ota_end(esp_ota_handle_t); int esp_ota_abort(esp_ota_handle_t);
int esp_partition_read(const esp_partition_t*, size_t, void*, size_t); int esp_partition_erase_range(const esp_partition_t*, size_t, size_t);
#define OTA_SIZE_UNKNOWN 0xffffffff
#define ESP_ERR_OTA_VALIDATE_FAILED 0x1503
