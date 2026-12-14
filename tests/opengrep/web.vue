<template>
  <!-- ruleid: ignore-comment -->
  <!-- eslint-disable-next-line vue/no-v-html -->
  <!-- ruleid: unsafe-html-vue -->
  <div v-html="body" />
  <!-- ruleid: unsafe-html-vue -->
  <div :innerHTML="body" />
  <!-- ok: unsafe-html-vue -->
  <div>{{ body }}</div>
  <!-- ruleid: explicit-any -->
  <Row :item="row as any" />
  <!-- ok: explicit-any -->
  <p title="Accepts: any file">Choose any file</p>
</template>
<script setup lang="ts">
// ruleid: explicit-any
const props = defineProps<{ body: any }>();

function show(el: HTMLElement) {
  // ruleid: unsafe-html-vue
  el.innerHTML = props.body;
  // ok: unsafe-html-vue
  el.innerHTML = "";
  // ok: unsafe-html-vue
  return el.innerHTML === props.body;
}
</script>
