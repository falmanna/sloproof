<template>
  <!-- ruleid: ignore-comment -->
  <!-- eslint-disable-next-line vue/no-v-html -->
  <!-- ruleid: unsafe-html-vue -->
  <div v-html="body" />
  <!-- ok: unsafe-html-vue -->
  <div>{{ body }}</div>
</template>
<script setup lang="ts">
// ruleid: explicit-any
const props = defineProps<{ body: any }>();
</script>
