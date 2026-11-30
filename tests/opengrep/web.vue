<template>
  <!-- ruleid: unsafe-html-vue -->
  <div v-html="body" />
  <!-- ok: unsafe-html-vue -->
  <div>{{ body }}</div>
</template>
<script setup lang="ts">
// ruleid: explicit-any
const props = defineProps<{ body: any }>();
</script>
