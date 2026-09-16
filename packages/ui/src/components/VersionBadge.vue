<script setup lang="ts">
defineProps<{ version: string }>()
</script>

<template>
  <span class="version-badge">v{{ version }}</span>
</template>
