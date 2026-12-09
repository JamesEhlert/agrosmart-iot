#pragma once
#include <cstddef>
#define MALLOC_CAP_8BIT 4
#define MALLOC_CAP_DEFAULT 4096
size_t heap_caps_get_largest_free_block(unsigned); size_t heap_caps_get_free_size(unsigned); size_t heap_caps_get_minimum_free_size(unsigned);
