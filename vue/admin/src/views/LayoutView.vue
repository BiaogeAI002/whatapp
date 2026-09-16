<script setup lang="ts">
import { SKELETON_TAG } from '@wa/features'
</script>

<template>
  <div class="p-4">
    <h1 class="text-lg font-bold">工作台（骨架占位）</h1>
    <p class="text-gray-500">共享包标记：{{ SKELETON_TAG }}</p>
    <router-view />
  </div>
</template>
